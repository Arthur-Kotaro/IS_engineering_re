# app/api/v1/tasks.py
import logging
from datetime import date
from typing import Optional, List
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.repositories.mastergraph_repo import MastergraphRepository
from app.services.access_client import check_project_access
from app.services.bus_client import init_local_graph, get_bus_url_for_group
from app.services import mastergraph_service as mgsvc
from app.ws.manager import manager

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Tasks"])


def _user_id(request: Request) -> int:
    uid = request.headers.get("X-User-ID")
    if not uid:
        raise HTTPException(401, "Missing X-User-ID")
    return int(uid)


def _token(request: Request) -> Optional[str]:
    auth = request.headers.get("Authorization")
    return auth.removeprefix("Bearer ").strip() if auth else None


class CreateTaskRequest(BaseModel):
    group_id: str
    title: str
    responsible_id: Optional[int] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    sort_order: Optional[int] = None
    parent_task_id: Optional[str] = None
    comment: Optional[str] = None


class UpdateTaskRequest(BaseModel):
    title: Optional[str] = None
    responsible_id: Optional[int] = None
    status: Optional[int] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    progress_current: Optional[int] = None
    progress_total: Optional[int] = None
    sort_order: Optional[int] = None
    comment: Optional[str] = None
    reason: Optional[str] = None


class ReorderTaskRequest(BaseModel):
    sort_order: int


class SetResponsibleRequest(BaseModel):
    responsible_id: int


@router.post("/{mg_id}/tasks", status_code=201)
async def create_task(mg_id: UUID, data: CreateTaskRequest, request: Request, db: AsyncSession = Depends(get_db)):
    user_id = _user_id(request)
    token = _token(request)
    try:
        task = await mgsvc.create_task(
            db, mg_id, user_id, token,
            group_id=data.group_id, title=data.title,
            responsible_id=data.responsible_id,
            start_date=date.fromisoformat(data.start_date) if data.start_date else None,
            end_date=date.fromisoformat(data.end_date) if data.end_date else None,
            sort_order=data.sort_order,
            parent_task_id=UUID(data.parent_task_id) if data.parent_task_id else None,
            comment=data.comment,
        )
    except mgsvc.TaskTitleConflictError as e:
        raise HTTPException(409, {"detail": "task_title_conflict", "conflicts": [
            {"title": t, "group_id": g} for g, t in e.conflicts
        ]})
    except mgsvc.MastergraphError as e:
        raise HTTPException(400, str(e))

    repo = MastergraphRepository(db)
    mg = await repo.get_by_id(mg_id)
    if task.responsible_id and mg:
        bus_url = get_bus_url_for_group(task.group_id)
        if bus_url:
            payload = {
                "project_id": mg.project_id, "task_id": str(task.task_id),
                "responsible_id": task.responsible_id, "title": task.title,
                "target_start": task.start_date.isoformat() if task.start_date else None,
                "target_end": task.end_date.isoformat() if task.end_date else None,
                "predecessor_end": None,
            }
            await init_local_graph(bus_url, payload)

    return {"task_id": str(task.task_id), "version": task.version, "sort_order": task.sort_order}


@router.post("/{mg_id}/tasks/batch")
async def create_tasks_batch(mg_id: UUID, data: dict, request: Request, db: AsyncSession = Depends(get_db)):
    """Batch create (задачи + зависимости). Body: {tasks: [...], dependencies: [...]}."""
    user_id = _user_id(request)
    token = _token(request)

    tasks_data = []
    for t in data.get("tasks", []):
        tasks_data.append({
            "batch_id": t.get("batch_id", ""),
            "group_id": t.get("group_id", ""),
            "title": t.get("title", ""),
            "responsible_id": t.get("responsible_id"),
            "start_date": date.fromisoformat(t["start_date"]) if t.get("start_date") else None,
            "end_date": date.fromisoformat(t["end_date"]) if t.get("end_date") else None,
            "sort_order": t.get("sort_order", 0),
            "comment": t.get("comment"),
        })
    deps_data = [{"predecessor_batch_id": d.get("predecessor_batch_id", ""),
                  "successor_batch_id": d.get("successor_batch_id", "")}
                 for d in data.get("dependencies", [])]

    try:
        created_tasks, created_deps = await mgsvc.create_tasks_batch(
            db, mg_id, user_id, token, tasks_data, deps_data
        )
    except mgsvc.TaskTitleConflictError as e:
        raise HTTPException(409, {"detail": "task_title_conflict", "conflicts": [
            {"title": t, "group_id": g} for g, t in e.conflicts
        ]})
    except mgsvc.MastergraphError as e:
        raise HTTPException(400, str(e))

    return {
        "tasks": [{"batch_id": t.get("batch_id", ""), "task_id": task.task_id,
                   "sort_order": task.sort_order}
                  for t, task in zip(tasks_data, created_tasks)],
        "dependencies": [dep.dep_id for dep in created_deps],
    }


@router.put("/{mg_id}/tasks/{task_id}")
async def update_task(mg_id: UUID, task_id: UUID, data: UpdateTaskRequest, request: Request, db: AsyncSession = Depends(get_db)):
    user_id = _user_id(request)
    token = _token(request)
    fields = {}
    if data.title is not None: fields["title"] = data.title
    if data.responsible_id is not None: fields["responsible_id"] = data.responsible_id
    if data.status is not None: fields["status"] = data.status
    if data.start_date is not None: fields["start_date"] = date.fromisoformat(data.start_date) if data.start_date else None
    if data.end_date is not None: fields["end_date"] = date.fromisoformat(data.end_date) if data.end_date else None
    if data.progress_current is not None: fields["progress_current"] = data.progress_current
    if data.progress_total is not None: fields["progress_total"] = data.progress_total
    if data.sort_order is not None: fields["sort_order"] = data.sort_order
    if data.comment is not None: fields["comment"] = data.comment
    try:
        task = await mgsvc.update_task(db, mg_id, task_id, user_id, token, fields, data.reason)
    except mgsvc.ReasonRequiredError as e:
        raise HTTPException(400, str(e))
    except mgsvc.MastergraphError as e:
        raise HTTPException(400, str(e))
    return {"task_id": str(task.task_id), "version": task.version, "sort_order": task.sort_order}


@router.put("/{mg_id}/tasks/{task_id}/sort_order")
async def reorder_task(mg_id: UUID, task_id: UUID, data: ReorderTaskRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """Перемещение задачи в new_sort_order (0-based) в пределах её группы."""
    user_id = _user_id(request)
    token = _token(request)
    try:
        task = await mgsvc.reorder_task(db, mg_id, task_id, user_id, token, data.sort_order)
    except mgsvc.MastergraphError as e:
        raise HTTPException(400, str(e))

    # WS diff: reorder
    await manager.broadcast(str(mg_id), {
        "type": "diff",
        "changes": [{
            "op": "reorder",
            "entity": "task",
            "id": str(task_id),
            "fields": {"sort_order": task.sort_order, "group_id": task.group_id},
        }],
    })
    return {"task_id": str(task.task_id), "sort_order": task.sort_order, "group_id": task.group_id}


@router.delete("/{mg_id}/tasks/{task_id}", status_code=204)
async def delete_task(mg_id: UUID, task_id: UUID, request: Request, db: AsyncSession = Depends(get_db)):
    user_id = _user_id(request)
    token = _token(request)
    repo = MastergraphRepository(db)
    mg = await repo.get_by_id(mg_id)
    if not mg:
        raise HTTPException(404, "Mastergraph not found")
    access = await check_project_access(mg.project_id, user_id, "edit_mastergraphic", token)
    if not access.get("has_access"):
        raise HTTPException(403, "Access denied")
    from app.models.mg_task import MgTask
    from app.models.mg_event import MgEntityType, MgEventType
    from app.repositories.event_repo import EventRepository
    from sqlalchemy import select
    from sqlalchemy.sql import func
    result = await db.execute(
        select(MgTask).where(MgTask.task_id == task_id, MgTask.mg_id == mg_id, MgTask.is_deleted == False)
    )
    task = result.scalar_one_or_none()
    if not task:
        raise HTTPException(404, "Task not found")
    task.is_deleted = True
    task.deleted_at = func.now()
    task.deleted_by = user_id
    task.version += 1
    event_repo = EventRepository(db)
    await event_repo.log(
        mg_id=mg_id, entity_type=MgEntityType.TASK, entity_id=task.task_id,
        event_type=MgEventType.DELETE, old_value={"title": task.title}, actor_id=user_id,
    )
    await db.commit()
    return None


@router.put("/{mg_id}/tasks/{task_id}/responsible")
async def set_responsible(mg_id: UUID, task_id: UUID, data: SetResponsibleRequest, request: Request, db: AsyncSession = Depends(get_db)):
    user_id = _user_id(request)
    token = _token(request)
    repo = MastergraphRepository(db)
    mg = await repo.get_by_id(mg_id)
    if not mg:
        raise HTTPException(404, "Mastergraph not found")
    access = await check_project_access(mg.project_id, user_id, "edit_mastergraphic", token)
    if not access.get("has_access"):
        raise HTTPException(403, "Access denied")
    tasks = await repo.get_tasks(mg_id)
    task = next((t for t in tasks if str(t.task_id) == str(task_id)), None)
    if not task:
        raise HTTPException(404, "Task not found")
    task.responsible_id = data.responsible_id
    task.version += 1
    await db.commit()
    await db.refresh(task)

    bus_url = get_bus_url_for_group(task.group_id)
    if bus_url:
        deps = await repo.get_dependencies(mg_id)
        predecessors = [d for d in deps if str(d.successor_id) == str(task_id)]
        predecessor_end = None
        if predecessors:
            pred_id = predecessors[0].predecessor_id
            pred_task = next((t for t in tasks if str(t.task_id) == str(pred_id)), None)
            if pred_task and pred_task.end_date:
                predecessor_end = pred_task.end_date.isoformat()
        payload = {
            "project_id": mg.project_id, "task_id": str(task.task_id),
            "responsible_id": data.responsible_id, "title": task.title,
            "target_start": task.start_date.isoformat() if task.start_date else None,
            "target_end": task.end_date.isoformat() if task.end_date else None,
            "predecessor_end": predecessor_end,
        }
        await init_local_graph(bus_url, payload)

    # Возвращаем полный detail response (как раньше)
    from app.api.v1.mastergraphs import _build_detail_response
    return await _build_detail_response(
        db, mg,
        await repo.get_tasks(mg_id),
        await repo.get_dependencies(mg_id),
        await repo.get_groups_for_mg(mg_id),
    )
