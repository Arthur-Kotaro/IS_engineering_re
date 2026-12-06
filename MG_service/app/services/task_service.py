# app/services/task_service.py
import logging
from datetime import date
from typing import Optional, List, Tuple
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.mastergraph import Mastergraph
from app.models.mg_task import MgTask
from app.models.mg_dependency import MgDependency
from app.models.mg_group import MgGroup
from app.models.mg_event import MgEntityType, MgEventType
from app.repositories.event_repo import EventRepository
from app.repositories.mastergraph_repo import MastergraphRepository
from app.services.common import (
    _get_mg,
    MastergraphError,
    ReasonRequiredError,
)

logger = logging.getLogger(__name__)


class TaskTitleConflictError(MastergraphError):
    def __init__(self, conflicts: List[Tuple[str, str]]):
        self.conflicts = conflicts
        super().__init__(f"Task title conflicts: {conflicts}")


async def _check_task_title_conflicts(
    db: AsyncSession, mg_id: UUID, pairs: List[Tuple[str, str]]
) -> List[Tuple[str, str]]:
    seen = set()
    duplicates_in_batch = []
    for pair in pairs:
        if pair in seen:
            duplicates_in_batch.append(pair)
        seen.add(pair)
    if duplicates_in_batch:
        return duplicates_in_batch

    repo = MastergraphRepository(db)
    return await repo.get_conflicts(mg_id, pairs)


async def _get_predecessor_end(db: AsyncSession, mg_id: UUID, task_id: UUID) -> Optional[str]:
    """Возвращает end_date ближайшего предшественника (если есть)."""
    dep_res = await db.execute(
        select(MgDependency).where(
            MgDependency.mg_id == mg_id,
            MgDependency.successor_id == task_id,
            MgDependency.is_deleted == False,
        )
    )
    preds = dep_res.scalars().all()
    if not preds:
        return None
    pred_res = await db.execute(select(MgTask).where(MgTask.task_id == preds[0].predecessor_id))
    pred = pred_res.scalar_one_or_none()
    if pred and pred.end_date:
        return pred.end_date.isoformat()
    return None


async def _notify_bus_about_dates(db: AsyncSession, mg: Mastergraph, task: MgTask):
    """MG → BUS: init_local_graph при изменении сроков задачи."""
    from app.services.bus_client import init_local_graph, get_bus_url_for_group
    bus_url = get_bus_url_for_group(task.group_id)
    if not bus_url:
        return
    pred_end = await _get_predecessor_end(db, mg.mg_id, task.task_id)
    payload = {
        "project_id": mg.project_id,
        "task_id": str(task.task_id),
        "responsible_id": task.responsible_id,
        "title": task.title,
        "target_start": task.start_date.isoformat() if task.start_date else None,
        "target_end": task.end_date.isoformat() if task.end_date else None,
        "predecessor_end": pred_end,
    }
    try:
        await init_local_graph(bus_url, payload)
    except Exception as e:
        logger.warning(f"_notify_bus_about_dates: {e}")


async def _check_group_attached(db: AsyncSession, mg_id: UUID, group_id: str) -> bool:
    result = await db.execute(
        select(MgGroup.mg_group_id).where(
            MgGroup.mg_id == mg_id,
            MgGroup.group_id == group_id,
            MgGroup.is_deleted == False,
        )
    )
    return result.scalar_one_or_none() is not None


async def create_task(
    db: AsyncSession,
    mg_id: UUID,
    user_id: int,
    token: Optional[str],
    group_id: str,
    title: str,
    responsible_id: Optional[int] = None,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    sort_order: Optional[int] = None,
    parent_task_id: Optional[UUID] = None,
    comment: Optional[str] = None,
) -> MgTask:
    mg = await _get_mg(db, mg_id)

    from app.services.access_client import check_project_access
    access = await check_project_access(mg.project_id, user_id, "edit_mastergraphic", token)
    if not access.get("has_access"):
        raise MastergraphError("Access denied")

    from app.models.task_group import TaskGroup
    tg = await db.execute(select(TaskGroup).where(TaskGroup.group_id == group_id, TaskGroup.is_deleted == False))
    if not tg.scalar_one_or_none():
        raise MastergraphError(f"Group '{group_id}' not found")

    if not await _check_group_attached(db, mg_id, group_id):
        raise MastergraphError(f"Group '{group_id}' is not attached to this mastergraph")

    repo = MastergraphRepository(db)
    conflicts = await _check_task_title_conflicts(db, mg_id, [(group_id, title)])
    if conflicts:
        raise TaskTitleConflictError(conflicts)

    # sort_order: явно задан или max+1 в группе
    if sort_order is None:
        sort_order = await repo.get_task_max_sort_order(mg_id, group_id)

    task = MgTask(
        mg_id=mg_id,
        group_id=group_id,
        title=title,
        responsible_id=responsible_id,
        status=0,
        start_date=start_date,
        end_date=end_date,
        forecast_start=start_date,
        forecast_end=end_date,
        progress_current=-1,
        progress_total=-1,
        sort_order=sort_order,
        parent_task_id=parent_task_id,
        comment=comment,
    )
    db.add(task)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise TaskTitleConflictError([(group_id, title)])

    event_repo = EventRepository(db)
    await event_repo.log(
        mg_id=mg_id, entity_type=MgEntityType.TASK, entity_id=task.task_id,
        event_type=MgEventType.CREATE,
        new_value={"title": task.title, "group_id": task.group_id,
                   "start_date": str(task.start_date), "end_date": str(task.end_date)},
        actor_id=user_id,
    )
    await db.commit()
    await db.refresh(task)

    if task.responsible_id:
        await _notify_bus_about_dates(db, mg, task)

    return task


async def create_tasks_batch(
    db: AsyncSession,
    mg_id: UUID,
    user_id: int,
    token: Optional[str],
    tasks_data: List[dict],
    dependencies_data: List[dict],
) -> Tuple[List[MgTask], List[MgDependency]]:
    mg = await _get_mg(db, mg_id)

    from app.services.access_client import check_project_access
    access = await check_project_access(mg.project_id, user_id, "edit_mastergraphic", token)
    if not access.get("has_access"):
        raise MastergraphError("Access denied")

    from app.models.task_group import TaskGroup
    group_ids = set(t["group_id"] for t in tasks_data)
    tg_res = await db.execute(
        select(TaskGroup.group_id).where(TaskGroup.group_id.in_(group_ids), TaskGroup.is_deleted == False)
    )
    existing_groups = set(g for g, in tg_res.all())
    missing_groups = group_ids - existing_groups
    if missing_groups:
        raise MastergraphError(f"Groups not found: {missing_groups}")

    mg_res = await db.execute(
        select(MgGroup.group_id).where(
            MgGroup.mg_id == mg_id,
            MgGroup.group_id.in_(group_ids),
            MgGroup.is_deleted == False,
        )
    )
    attached_groups = set(g for g, in mg_res.all())
    not_attached = group_ids - attached_groups
    if not_attached:
        raise MastergraphError(f"Groups not attached to this mastergraph: {not_attached}")

    pairs = [(t["group_id"], t["title"]) for t in tasks_data]
    conflicts = await _check_task_title_conflicts(db, mg_id, pairs)
    if conflicts:
        raise TaskTitleConflictError(conflicts)

    repo = MastergraphRepository(db)

    created_tasks: List[MgTask] = []
    batch_map: dict[str, UUID] = {}
    try:
        # sort_order: max+1 в каждой группе (счётчик по группам)
        group_next_order: dict[str, int] = {}
        for gid in group_ids:
            group_next_order[gid] = await repo.get_task_max_sort_order(mg_id, gid)

        for t in tasks_data:
            gid = t["group_id"]
            task = MgTask(
                mg_id=mg_id,
                group_id=gid,
                title=t["title"],
                responsible_id=t.get("responsible_id"),
                status=0,
                start_date=t.get("start_date"),
                end_date=t.get("end_date"),
                forecast_start=t.get("start_date"),
                forecast_end=t.get("end_date"),
                progress_current=-1,
                progress_total=-1,
                sort_order=group_next_order[gid],
                comment=t.get("comment"),
            )
            group_next_order[gid] += 1
            db.add(task)
            await db.flush()
            created_tasks.append(task)
            batch_map[t["batch_id"]] = task.task_id

        created_deps: List[MgDependency] = []
        for d in dependencies_data:
            pred_bid = d["predecessor_batch_id"]
            succ_bid = d["successor_batch_id"]
            if pred_bid not in batch_map or succ_bid not in batch_map:
                raise MastergraphError(f"Dependency batch_id not found: {pred_bid} -> {succ_bid}")
            dep = MgDependency(
                mg_id=mg_id,
                predecessor_id=batch_map[pred_bid],
                successor_id=batch_map[succ_bid],
                dep_type="finish_to_start",
            )
            db.add(dep)
            await db.flush()
            created_deps.append(dep)

        event_repo = EventRepository(db)
        for t in created_tasks:
            await event_repo.log(
                mg_id=mg_id, entity_type=MgEntityType.TASK, entity_id=t.task_id,
                event_type=MgEventType.CREATE,
                new_value={"title": t.title, "group_id": t.group_id,
                           "start_date": str(t.start_date), "end_date": str(t.end_date)},
                actor_id=user_id,
            )
        for dep in created_deps:
            await event_repo.log(
                mg_id=mg_id, entity_type=MgEntityType.DEPENDENCY, entity_id=dep.dep_id,
                event_type=MgEventType.CREATE,
                new_value={"predecessor_id": str(dep.predecessor_id),
                           "successor_id": str(dep.successor_id)},
                actor_id=user_id,
            )

        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise TaskTitleConflictError([(t["group_id"], t["title"]) for t in tasks_data])
    except Exception:
        await db.rollback()
        raise

    for t in created_tasks:
        await db.refresh(t)

    for t in created_tasks:
        if t.responsible_id:
            await _notify_bus_about_dates(db, mg, t)

    return created_tasks, created_deps


async def update_task(
    db: AsyncSession,
    mg_id: UUID,
    task_id: UUID,
    user_id: int,
    token: Optional[str],
    fields: dict,
    reason: Optional[str] = None,
) -> MgTask:
    mg = await _get_mg(db, mg_id)

    from app.services.access_client import check_project_access
    access = await check_project_access(mg.project_id, user_id, "edit_mastergraphic", token)
    if not access.get("has_access"):
        raise MastergraphError("Access denied")

    repo = MastergraphRepository(db)
    task = await repo.get_task_by_id(mg_id, task_id)
    if not task:
        raise MastergraphError("Task not found")

    date_fields = {"start_date", "end_date"}
    changing_dates = any(f in fields for f in date_fields)
    if mg.is_approved and changing_dates and not reason:
        raise ReasonRequiredError("Reason is required for date changes in approved mode")

    event_repo = EventRepository(db)
    changes = []

    allowed = {"title", "responsible_id", "status", "start_date", "end_date",
               "progress_current", "progress_total", "sort_order", "comment"}

    dates_old = None
    if changing_dates:
        dates_old = {
            "start_date": task.start_date.isoformat() if task.start_date else None,
            "end_date": task.end_date.isoformat() if task.end_date else None,
        }

    for field, value in fields.items():
        if field not in allowed:
            continue
        old = getattr(task, field)
        if old == value:
            continue
        setattr(task, field, value)
        if field not in date_fields:
            changes.append({
                "field": field,
                "old": str(old) if old is not None else None,
                "new": str(value) if value is not None else None,
            })

    dates_new = None
    if dates_old is not None:
        dates_new = {
            "start_date": task.start_date.isoformat() if task.start_date else None,
            "end_date": task.end_date.isoformat() if task.end_date else None,
        }
        if dates_old != dates_new:
            changes.append({"field": "dates", "old": dates_old, "new": dates_new})

    if not changes:
        return task

    task.version += 1

    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise MastergraphError("Integrity error (возможно, дубль title или sort_order)")

    for ch in changes:
        is_dates = ch["field"] == "dates"
        await event_repo.log(
            mg_id=mg.mg_id,
            entity_type=MgEntityType.TASK,
            entity_id=task.task_id,
            event_type=MgEventType.UPDATE,
            field=ch["field"],
            old_value=ch["old"] if is_dates else {"value": ch["old"]},
            new_value=ch["new"] if is_dates else {"value": ch["new"]},
            reason=reason,
            actor_id=user_id,
        )

    await db.commit()
    await db.refresh(task)

    responsible_changed = any(c["field"] == "responsible_id" for c in changes)
    dates_changed = (dates_old is not None and dates_old != dates_new)
    if (dates_changed or responsible_changed) and task.responsible_id:
        await _notify_bus_about_dates(db, mg, task)

    return task


async def reorder_task(
    db: AsyncSession,
    mg_id: UUID,
    task_id: UUID,
    user_id: int,
    token: Optional[str],
    new_sort_order: int,
) -> MgTask:
    """
    Перемещает задачу в new_sort_order (0-based) в пределах её группы.
    Транзакция: shift соседей + set. WS diff broadcast — на уровне API.
    """
    mg = await _get_mg(db, mg_id)

    from app.services.access_client import check_project_access
    access = await check_project_access(mg.project_id, user_id, "edit_mastergraphic", token)
    if not access.get("has_access"):
        raise MastergraphError("Access denied")

    repo = MastergraphRepository(db)
    task = await repo.get_task_by_id(mg_id, task_id)
    if not task:
        raise MastergraphError("Task not found")

    old_order = task.sort_order
    if new_sort_order < 0:
        raise MastergraphError("new_sort_order must be >= 0")

    try:
        ok = await repo.reorder_task(mg_id, task_id, new_sort_order)
        if not ok:
            raise MastergraphError("Reorder failed")
        await db.commit()
        await db.refresh(task)
    except IntegrityError as e:
        await db.rollback()
        logger.error(f"reorder_task IntegrityError: {e!r}", exc_info=True)
        raise MastergraphError(f"Integrity error при reorder (sort_order): {e}")

    logger.info(f"reorder_task: mg={mg_id} task={task_id} {old_order} -> {new_sort_order}")
    return task
