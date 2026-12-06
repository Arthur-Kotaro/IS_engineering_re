# app/services/dependency_service.py
import logging
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.mg_task import MgTask
from app.models.mg_dependency import MgDependency
from app.models.mg_event import MgEntityType, MgEventType
from app.repositories.event_repo import EventRepository
from app.repositories.mastergraph_repo import MastergraphRepository
from app.services.common import _get_mg, MastergraphError
from app.services.task_service import _notify_bus_about_dates

logger = logging.getLogger(__name__)


async def create_dependency(
    db: AsyncSession,
    mg_id: UUID,
    user_id: int,
    token: Optional[str],
    predecessor_id: UUID,
    successor_id: UUID,
) -> MgDependency:
    mg = await _get_mg(db, mg_id)

    from app.services.access_client import check_project_access
    access = await check_project_access(mg.project_id, user_id, "edit_mastergraphic", token)
    if not access.get("has_access"):
        raise MastergraphError("Access denied")

    if predecessor_id == successor_id:
        raise MastergraphError("predecessor_id == successor_id")

    res = await db.execute(
        select(MgTask.task_id).where(
            MgTask.mg_id == mg_id,
            MgTask.task_id.in_([predecessor_id, successor_id]),
            MgTask.is_deleted == False,
        )
    )
    found = set(t for t, in res.all())
    if len(found) != 2:
        raise MastergraphError("Task not found in this mastergraph")

    existing = await db.execute(
        select(MgDependency).where(
            MgDependency.mg_id == mg_id,
            MgDependency.predecessor_id == predecessor_id,
            MgDependency.successor_id == successor_id,
            MgDependency.is_deleted == False,
        )
    )
    if existing.scalar_one_or_none():
        raise MastergraphError("Dependency already exists")

    dep = MgDependency(
        mg_id=mg_id,
        predecessor_id=predecessor_id,
        successor_id=successor_id,
        dep_type="finish_to_start",
    )
    db.add(dep)
    await db.flush()

    event_repo = EventRepository(db)
    await event_repo.log(
        mg_id=mg_id, entity_type=MgEntityType.DEPENDENCY, entity_id=dep.dep_id,
        event_type=MgEventType.CREATE,
        new_value={"predecessor_id": str(predecessor_id), "successor_id": str(successor_id)},
        actor_id=user_id,
    )
    await db.commit()
    await db.refresh(dep)

    succ_res = await db.execute(select(MgTask).where(MgTask.task_id == successor_id))
    succ = succ_res.scalar_one_or_none()
    if succ and succ.responsible_id:
        await _notify_bus_about_dates(db, mg, succ)

    return dep


async def delete_dependency(
    db: AsyncSession,
    mg_id: UUID,
    dep_id: UUID,
    user_id: int,
    token: Optional[str],
):
    mg = await _get_mg(db, mg_id)

    from app.services.access_client import check_project_access
    access = await check_project_access(mg.project_id, user_id, "edit_mastergraphic", token)
    if not access.get("has_access"):
        raise MastergraphError("Access denied")

    repo = MastergraphRepository(db)
    dep = await repo.get_dependency(mg_id, dep_id)
    if not dep:
        raise MastergraphError("Dependency not found")

    dep.is_deleted = True
    dep.deleted_at = datetime.now(timezone.utc)
    dep.deleted_by = user_id

    event_repo = EventRepository(db)
    await event_repo.log(
        mg_id=mg_id, entity_type=MgEntityType.DEPENDENCY, entity_id=dep.dep_id,
        event_type=MgEventType.DELETE,
        old_value={"predecessor_id": str(dep.predecessor_id), "successor_id": str(dep.successor_id)},
        actor_id=user_id,
    )
    await db.commit()
