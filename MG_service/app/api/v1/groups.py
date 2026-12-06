# app/api/v1/groups.py
import logging
from typing import Optional, List
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.repositories.mastergraph_repo import MastergraphRepository
from app.repositories.mg_group_repo import MgGroupRepository
from app.schemas.mastergraph import CreateGroupsRequest, CreateCustomGroupRequest, RenameGroupRequest
from app.services.access_client import check_project_access
from app.ws.manager import manager

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Groups"])


def _user_id(request: Request) -> int:
    uid = request.headers.get("X-User-ID")
    if not uid:
        raise HTTPException(401, "Missing X-User-ID")
    return int(uid)


def _token(request: Request) -> Optional[str]:
    auth = request.headers.get("Authorization")
    return auth.removeprefix("Bearer ").strip() if auth else None


class ReorderGroupRequest(BaseModel):
    sort_order: int


@router.get("/{mg_id}/default-groups")
async def get_default_groups(mg_id: UUID, request: Request, db: AsyncSession = Depends(get_db)):
    user_id = _user_id(request)
    token = _token(request)
    repo = MastergraphRepository(db)
    mg = await repo.get_by_id(mg_id)
    if not mg:
        raise HTTPException(404, "Mastergraph not found")
    access = await check_project_access(mg.project_id, user_id, "view_project", token)
    if not access.get("has_access"):
        raise HTTPException(403, "Access denied")

    from app.models.task_group import TaskGroup
    from app.config import load_bus_instances
    bus_instances = load_bus_instances()
    result = await db.execute(
        select(TaskGroup).where(TaskGroup.is_deleted == False).order_by(TaskGroup.group_id)
    )
    groups = result.scalars().all()
    return [
        {"group_id": g.group_id, "name": g.name, "description": g.description,
         "bus_instance_id": g.bus_instance_id,
         "bus_url": bus_instances.get(g.group_id, {}).get("url")}
        for g in groups
    ]


@router.post("/{mg_id}/groups")
async def create_mg_groups(mg_id: UUID, data: CreateGroupsRequest, request: Request, db: AsyncSession = Depends(get_db)):
    user_id = _user_id(request)
    token = _token(request)
    repo = MastergraphRepository(db)
    mg = await repo.get_by_id(mg_id)
    if not mg:
        raise HTTPException(404, "Mastergraph not found")
    access = await check_project_access(mg.project_id, user_id, "edit_mastergraphic", token)
    if not access.get("has_access"):
        raise HTTPException(403, "Access denied")

    mg_repo = MgGroupRepository(db)
    n = len(data.group_ids)

    if data.after_group_id:
        after_order = await mg_repo.get_sort_order(mg_id, data.after_group_id)
        if after_order is None:
            logger.warning(
                f"create_mg_groups: after_group_id {data.after_group_id!r} not found in mg {mg_id}, "
                f"falling back to position={data.position!r}"
            )
            if data.position == "top":
                base = await repo.get_group_max_sort_order(mg_id) - (n - 1)
            else:
                base = await repo.get_group_max_sort_order(mg_id)
        else:
            await mg_repo.shift_sort_orders_after(mg_id, after_order, n)
            if data.position == "top":
                base = after_order
            else:
                base = after_order + 1
    else:
        if data.position == "top":
            base = await repo.min_sort_order(mg_id) - (n - 1)
        else:
            base = await repo.get_group_max_sort_order(mg_id)

    created = []
    for i, gid in enumerate(data.group_ids):
        mg_g = await mg_repo.add(mg_id, gid, sort_order=base + i)
        if mg_g:
            created.append(gid)
    await db.commit()

    groups = await repo.get_groups_for_mg(mg_id)
    is_pure = await repo.is_pure(mg_id)
    return {"created": created, "groups": groups, "is_pure": is_pure}


@router.post("/{mg_id}/groups/custom")
async def create_custom_group(mg_id: UUID, data: CreateCustomGroupRequest, request: Request, db: AsyncSession = Depends(get_db)):
    user_id = _user_id(request)
    token = _token(request)
    repo = MastergraphRepository(db)
    mg = await repo.get_by_id(mg_id)
    if not mg:
        raise HTTPException(404, "Mastergraph not found")
    access = await check_project_access(mg.project_id, user_id, "edit_mastergraphic", token)
    if not access.get("has_access"):
        raise HTTPException(403, "Access denied")

    from app.models.task_group import TaskGroup
    import re, uuid as _uuid
    slug = re.sub(r'[^a-zA-Z0-9_]+', '_', data.name.lower()).strip('_')[:30] or "custom"
    group_id = f"{slug}_{_uuid.uuid4().hex[:6]}"

    tg = TaskGroup(group_id=group_id, name=data.name, description=data.description,
                   bus_instance_id="other_bus")
    db.add(tg)
    await db.flush()

    mg_repo = MgGroupRepository(db)
    if data.after_group_id:
        after_order = await mg_repo.get_sort_order(mg_id, data.after_group_id)
        if after_order is None:
            logger.warning(
                f"create_custom_group: after_group_id {data.after_group_id!r} not found in mg {mg_id}, "
                f"falling back to position={data.position!r}"
            )
            if data.position == "top":
                sort_order = await repo.min_sort_order(mg_id)
            else:
                sort_order = await repo.get_group_max_sort_order(mg_id)
        else:
            await mg_repo.shift_sort_orders_after(mg_id, after_order, 1)
            if data.position == "top":
                sort_order = after_order
            else:
                sort_order = after_order + 1
    else:
        if data.position == "top":
            sort_order = await repo.min_sort_order(mg_id)
        else:
            sort_order = await repo.get_group_max_sort_order(mg_id)

    mg_g = await mg_repo.add(mg_id, group_id, sort_order=sort_order)
    if mg_g is None:
        await db.rollback()
        raise HTTPException(500, f"Failed to attach group '{group_id}' to mastergraph")
    await db.commit()

    groups = await repo.get_groups_for_mg(mg_id)
    is_pure = await repo.is_pure(mg_id)
    return {"group_id": group_id, "groups": groups, "is_pure": is_pure}


@router.put("/{mg_id}/groups/{group_id}/rename")
async def rename_group(mg_id: UUID, group_id: str, data: RenameGroupRequest, request: Request, db: AsyncSession = Depends(get_db)):
    user_id = _user_id(request)
    token = _token(request)
    repo = MastergraphRepository(db)
    mg = await repo.get_by_id(mg_id)
    if not mg:
        raise HTTPException(404, "Mastergraph not found")
    access = await check_project_access(mg.project_id, user_id, "edit_mastergraphic", token)
    if not access.get("has_access"):
        raise HTTPException(403, "Access denied")

    from app.models.task_group import TaskGroup
    tg_res = await db.execute(
        select(TaskGroup).where(TaskGroup.group_id == group_id, TaskGroup.is_deleted == False)
    )
    tg = tg_res.scalar_one_or_none()
    if not tg:
        raise HTTPException(404, "Group not found")

    tg.name = data.name
    await db.commit()

    groups = await repo.get_groups_for_mg(mg_id)
    return {"group_id": group_id, "name": data.name, "groups": groups}


@router.put("/{mg_id}/groups/{group_id}/sort_order")
async def reorder_group(mg_id: UUID, group_id: str, data: ReorderGroupRequest, request: Request, db: AsyncSession = Depends(get_db)):
    """Перемещение группы в new_sort_order (0-based) в пределах МГ."""
    user_id = _user_id(request)
    token = _token(request)
    repo = MastergraphRepository(db)
    mg = await repo.get_by_id(mg_id)
    if not mg:
        raise HTTPException(404, "Mastergraph not found")
    access = await check_project_access(mg.project_id, user_id, "edit_mastergraphic", token)
    if not access.get("has_access"):
        raise HTTPException(403, "Access denied")

    from sqlalchemy.exc import IntegrityError
    try:
        ok = await repo.reorder_group(mg_id, group_id, data.sort_order)
        if not ok:
            raise HTTPException(400, "Reorder failed")
        await db.commit()
    except IntegrityError as e:
        await db.rollback()
        logger.error(f"reorder_group IntegrityError: {e!r}", exc_info=True)
        raise HTTPException(400, f"Integrity error при reorder (sort_order): {e}")

    if not ok:
        raise HTTPException(400, "Reorder failed")
    await db.commit()

    await manager.broadcast(str(mg_id), {
        "type": "diff",
        "changes": [{
            "op": "reorder",
            "entity": "group",
            "id": group_id,
            "fields": {"sort_order": data.sort_order},
        }],
    })
    return {"group_id": group_id, "sort_order": data.sort_order}


@router.delete("/{mg_id}/groups/{group_id}", status_code=204)
async def delete_mg_group(mg_id: UUID, group_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    user_id = _user_id(request)
    token = _token(request)
    repo = MastergraphRepository(db)
    mg = await repo.get_by_id(mg_id)
    if not mg:
        raise HTTPException(404, "Mastergraph not found")
    access = await check_project_access(mg.project_id, user_id, "edit_mastergraphic", token)
    if not access.get("has_access"):
        raise HTTPException(403, "Access denied")
    mg_repo = MgGroupRepository(db)
    ok = await mg_repo.remove(mg_id, group_id, user_id)
    if not ok:
        raise HTTPException(404, "Group not found in this mastergraph")
    await db.commit()
    return None
