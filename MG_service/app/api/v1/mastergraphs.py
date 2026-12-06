# app/api/v1/mastergraphs.py
# МГ: list, get, access, create, status, milestones, history.
# Tasks / Groups / Dependencies — вынесены в tasks.py / groups.py / dependencies.py
# (файл был > 450 строк, разбит по назначению).

import logging
from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Request, Query
from typing import List, Optional
from uuid import UUID
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.repositories.mastergraph_repo import MastergraphRepository
from app.repositories.milestone_repo import MilestoneRepository
from app.repositories.mg_group_repo import MgGroupRepository
from app.repositories.event_repo import EventRepository
from app.schemas.mastergraph import (
    MastergraphResponse, MastergraphDetailResponse,
    MastergraphCreate, CanEditResponse,
)
from app.services.access_client import check_project_access, list_accessible_projects
from app.services.bus_client import get_bus_url_for_group, get_local_graph_state
from app.services.user_client import get_user_name
from app.services import mastergraph_service as mgsvc

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/mastergraphs", tags=["Mastergraphs"])


# Кэш local_graph_state в памяти MG: task_id -> state
# (при недоступном BUS не сбрасываем состояние)
_lg_state_cache: dict[str, int] = {}


def _user_id(request: Request) -> int:
    uid = request.headers.get("X-User-ID")
    if not uid:
        raise HTTPException(401, "Missing X-User-ID")
    return int(uid)


def _token(request: Request) -> Optional[str]:
    auth = request.headers.get("Authorization")
    return auth.removeprefix("Bearer ").strip() if auth else None


class ApproveRequest(BaseModel):
    reason: Optional[str] = None


class UpdateMilestoneRequest(BaseModel):
    planned_date: Optional[str] = None
    reason: Optional[str] = None


class CompleteMilestoneRequest(BaseModel):
    actual_date: Optional[str] = None


async def _build_detail_response(db, mg, tasks, deps, groups) -> dict:
    repo = MastergraphRepository(db)
    date_history = await repo.get_date_history(mg.mg_id)
    milestone_history = await repo.get_milestone_history(mg.mg_id)

    enriched_tasks = []
    for t in tasks:
        resp_name = None
        if t.responsible_id:
            resp_name = await get_user_name(t.responsible_id)
        bus_url = get_bus_url_for_group(t.group_id)
        task_key = str(t.task_id)
        lg_state_raw = await get_local_graph_state(bus_url, task_key) if bus_url else 0
        if lg_state_raw is None:
            lg_state = _lg_state_cache.get(task_key, 0)
        else:
            lg_state = lg_state_raw
            _lg_state_cache[task_key] = lg_state
        enriched_tasks.append({
            "task_id": t.task_id, "mg_id": t.mg_id, "group_id": t.group_id,
            "parent_task_id": t.parent_task_id, "title": t.title,
            "responsible_id": t.responsible_id, "responsible_name": resp_name,
            "local_graph_state": lg_state, "status": t.status,
            "start_date": t.start_date, "end_date": t.end_date,
            "forecast_start": t.forecast_start, "forecast_end": t.forecast_end,
            "progress_current": t.progress_current, "progress_total": t.progress_total,
            "sort_order": t.sort_order, "comment": t.comment, "version": t.version,
            "date_history": date_history.get(str(t.task_id), []),
        })

    ms_repo = MilestoneRepository(db)
    milestones = await ms_repo.list_by_mg(mg.mg_id)
    is_pure = await repo.is_pure(mg.mg_id)

    return {
        "mg_id": mg.mg_id, "project_id": mg.project_id, "name": mg.name,
        "version": mg.version, "is_approved": mg.is_approved, "is_pure": is_pure,
        "typology_name": mg.typology_name,
        "created_by": mg.created_by, "created_at": mg.created_at, "updated_at": mg.updated_at,
        "tasks": enriched_tasks, "dependencies": deps,
        "milestones": [
            {"milestone_id": m.milestone_id, "mg_id": m.mg_id,
             "abbreviation": m.abbreviation, "full_name": m.full_name,
             "tooltip": m.tooltip, "week_offset": m.week_offset,
             "planned_date": m.planned_date, "actual_date": m.actual_date,
             "status": m.status, "sort_order": m.sort_order, "version": m.version,
             "reschedule_history": milestone_history.get(str(m.milestone_id), [])}
            for m in milestones
        ],
        "groups": groups,
    }


@router.get("", response_model=List[MastergraphResponse])
async def list_mastergraphs(request: Request, permission: str = "view_project", db: AsyncSession = Depends(get_db)):
    user_id = _user_id(request)
    token = _token(request)
    accessible = await list_accessible_projects(user_id, permission, token)
    project_ids = [p["project_id"] for p in accessible]
    if not project_ids:
        return []
    repo = MastergraphRepository(db)
    mss = await repo.list_by_project_ids(project_ids)
    result = []
    for mg in mss:
        is_pure = await repo.is_pure(mg.mg_id)
        result.append({
            "mg_id": mg.mg_id, "project_id": mg.project_id, "name": mg.name,
            "version": mg.version, "is_approved": mg.is_approved, "is_pure": is_pure,
            "typology_name": mg.typology_name, "created_by": mg.created_by,
            "created_at": mg.created_at, "updated_at": mg.updated_at,
        })
    return result


@router.get("/{mg_id}", response_model=MastergraphDetailResponse)
async def get_mastergraph(mg_id: UUID, request: Request, db: AsyncSession = Depends(get_db)):
    user_id = _user_id(request)
    token = _token(request)
    repo = MastergraphRepository(db)
    mg = await repo.get_by_id(mg_id)
    if not mg:
        raise HTTPException(404, "Mastergraph not found")
    access = await check_project_access(mg.project_id, user_id, "view_project", token)
    if not access.get("has_access"):
        raise HTTPException(403, "Access denied")
    tasks = await repo.get_tasks(mg_id)
    deps = await repo.get_dependencies(mg_id)
    groups = await repo.get_groups_for_mg(mg_id)
    return await _build_detail_response(db, mg, tasks, deps, groups)


@router.get("/{mg_id}/access", response_model=CanEditResponse)
async def check_mg_access(mg_id: UUID, request: Request, db: AsyncSession = Depends(get_db)):
    user_id = _user_id(request)
    token = _token(request)
    repo = MastergraphRepository(db)
    mg = await repo.get_by_id(mg_id)
    if not mg:
        raise HTTPException(404, "Mastergraph not found")
    edit = await check_project_access(mg.project_id, user_id, "edit_mastergraphic", token)
    view = await check_project_access(mg.project_id, user_id, "view_project", token)
    return {
        "can_edit": bool(edit.get("has_access")),
        "can_view": bool(view.get("has_access")),
        "reason": edit.get("reason"),
        "is_approved": mg.is_approved,
    }


@router.post("", response_model=MastergraphResponse, status_code=201)
async def create_mastergraph_legacy(data: MastergraphCreate, request: Request, db: AsyncSession = Depends(get_db)):
    user_id = _user_id(request)
    token = _token(request)
    access = await check_project_access(data.project_id, user_id, "edit_mastergraphic", token)
    if not access.get("has_access"):
        raise HTTPException(403, "Access denied")
    repo = MastergraphRepository(db)
    existing = await repo.get_by_project_id(data.project_id)
    if existing:
        raise HTTPException(409, "Mastergraph for this project already exists")
    return await repo.create(data.project_id, data.name, user_id)


# ---------------- Статус МГ ----------------

@router.put("/{mg_id}/status")
async def approve_mastergraph(mg_id: UUID, data: ApproveRequest, request: Request, db: AsyncSession = Depends(get_db)):
    user_id = _user_id(request)
    token = _token(request)
    try:
        mg = await mgsvc.approve_mastergraph(db, mg_id, user_id, token, data.reason)
    except mgsvc.NotCveError as e:
        raise HTTPException(403, str(e))
    except mgsvc.AlreadyApprovedError as e:
        raise HTTPException(409, str(e))
    except mgsvc.FirstMilestoneCompletedError as e:
        raise HTTPException(400, str(e))
    except mgsvc.MastergraphError as e:
        raise HTTPException(400, str(e))
    return {"mg_id": str(mg.mg_id), "is_approved": mg.is_approved, "approved_at": mg.approved_at, "approved_by": mg.approved_by}


# ---------------- Вехи ----------------

@router.put("/{mg_id}/milestones/{milestone_id}")
async def update_milestone(mg_id: UUID, milestone_id: UUID, data: UpdateMilestoneRequest, request: Request, db: AsyncSession = Depends(get_db)):
    user_id = _user_id(request)
    token = _token(request)
    new_date = date.fromisoformat(data.planned_date) if data.planned_date else None
    try:
        ms = await mgsvc.update_milestone(db, mg_id, milestone_id, user_id, token, new_date, data.reason)
    except mgsvc.ReasonRequiredError as e:
        raise HTTPException(400, str(e))
    except mgsvc.MastergraphError as e:
        raise HTTPException(400, str(e))
    return {"milestone_id": str(ms.milestone_id), "planned_date": ms.planned_date, "status": ms.status, "version": ms.version}


@router.put("/{mg_id}/milestones/{milestone_id}/complete")
async def complete_milestone(mg_id: UUID, milestone_id: UUID, data: CompleteMilestoneRequest, request: Request, db: AsyncSession = Depends(get_db)):
    user_id = _user_id(request)
    token = _token(request)
    actual = date.fromisoformat(data.actual_date) if data.actual_date else None
    try:
        ms = await mgsvc.complete_milestone(db, mg_id, milestone_id, user_id, token, actual)
    except mgsvc.DraftModeError as e:
        raise HTTPException(403, str(e))
    except mgsvc.MastergraphError as e:
        raise HTTPException(400, str(e))
    return {"milestone_id": str(ms.milestone_id), "status": ms.status, "actual_date": ms.actual_date, "version": ms.version}


# ---------------- История ----------------

@router.get("/{mg_id}/history")
async def get_history(
    mg_id: UUID,
    request: Request,
    entity_type: Optional[str] = Query(None),
    entity_id: Optional[UUID] = Query(None),
    limit: int = 500,
    db: AsyncSession = Depends(get_db),
):
    user_id = _user_id(request)
    token = _token(request)
    repo = MastergraphRepository(db)
    mg = await repo.get_by_id(mg_id)
    if not mg:
        raise HTTPException(404, "Mastergraph not found")
    access = await check_project_access(mg.project_id, user_id, "view_project", token)
    if not access.get("has_access"):
        raise HTTPException(403, "Access denied")
    event_repo = EventRepository(db)
    events = await event_repo.list_by_entity(mg_id, entity_type, entity_id, limit)
    return {
        "mg_id": str(mg_id),
        "events": [
            {"event_id": str(e.event_id), "entity_type": e.entity_type,
             "entity_id": str(e.entity_id), "event_type": e.event_type,
             "field": e.field, "old_value": e.old_value, "new_value": e.new_value,
             "reason": e.reason, "actor_id": e.actor_id,
             "created_at": e.created_at.isoformat() if e.created_at else None}
            for e in events
        ],
    }


# ============================================================
# Подключение подроутеров (tasks, groups, dependencies).
# Вынесено в отдельные файлы (файл был > 450 строк → делим по назначению).
# ============================================================
from app.api.v1 import tasks as _tasks_module
from app.api.v1 import groups as _groups_module
from app.api.v1 import dependencies as _dependencies_module

router.include_router(_tasks_module.router)
router.include_router(_groups_module.router)
router.include_router(_dependencies_module.router)
