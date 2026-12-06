# app/services/mastergraph_service.py
import logging
from datetime import date, datetime, timezone
from typing import Optional
from uuid import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.mastergraph import Mastergraph
from app.models.mg_milestone import MgMilestone, MgMilestoneStatus
from app.models.mg_status_history import MgStatusHistory
from app.models.mg_event import MgEntityType, MgEventType
from app.repositories.event_repo import EventRepository
from app.repositories.milestone_repo import MilestoneRepository

# Общие исключения и хелперы (вынесены в common.py)
from app.services.common import (
    MastergraphError,
    NotCveError,
    AlreadyApprovedError,
    FirstMilestoneCompletedError,
    DraftModeError,
    ReasonRequiredError,
    _get_mg,
    _is_cve,
)

# Реэкспорт для обратной совместимости (mgsvc.create_task и т.д.)
from app.services.task_service import (
    create_task,
    create_tasks_batch,
    update_task,
    reorder_task,
    TaskTitleConflictError,
    _get_predecessor_end,
    _notify_bus_about_dates,
)
from app.services.dependency_service import (
    create_dependency,
    delete_dependency,
)

logger = logging.getLogger(__name__)

async def approve_mastergraph(
    db: AsyncSession,
    mg_id: UUID,
    user_id: int,
    token: Optional[str],
    reason: Optional[str] = None,
) -> Mastergraph:
    mg = await _get_mg(db, mg_id)

    if mg.is_approved:
        raise AlreadyApprovedError("Mastergraph is already approved")

    if not await _is_cve(db, mg, user_id, token):
        raise NotCveError("Only CVE can approve mastergraph")

    ms_repo = MilestoneRepository(db)
    first = await ms_repo.first_milestone(mg_id)
    if first and first.status == MgMilestoneStatus.COMPLETED:
        raise FirstMilestoneCompletedError(
            f"First milestone '{first.abbreviation}' is already completed"
        )

    old_status = "approved" if mg.is_approved else "draft"
    mg.is_approved = True
    mg.approved_at = datetime.now(timezone.utc)
    mg.approved_by = user_id
    mg.version += 1

    history = MgStatusHistory(
        mg_id=mg.mg_id,
        old_status=old_status,
        new_status="approved",
        reason=reason,
        actor_id=user_id,
    )
    db.add(history)

    event_repo = EventRepository(db)
    await event_repo.log(
        mg_id=mg.mg_id,
        entity_type=MgEntityType.MASTERGRAPH,
        entity_id=mg.mg_id,
        event_type=MgEventType.APPROVE,
        old_value={"is_approved": False},
        new_value={"is_approved": True},
        reason=reason,
        actor_id=user_id,
    )

    await db.commit()
    await db.refresh(mg)
    return mg


async def update_milestone(
    db: AsyncSession,
    mg_id: UUID,
    milestone_id: UUID,
    user_id: int,
    token: Optional[str],
    new_planned_date: Optional[date] = None,
    reason: Optional[str] = None,
) -> MgMilestone:
    mg = await _get_mg(db, mg_id)

    from app.services.access_client import check_project_access
    access = await check_project_access(mg.project_id, user_id, "edit_mastergraphic", token)
    if not access.get("has_access"):
        raise MastergraphError("Access denied")

    ms_repo = MilestoneRepository(db)
    ms = await ms_repo.get_by_id(milestone_id)
    if not ms or ms.mg_id != mg_id:
        raise MastergraphError("Milestone not found")

    if ms.status == MgMilestoneStatus.COMPLETED:
        raise MastergraphError("Cannot reschedule completed milestone")

    if mg.is_approved and not reason:
        raise ReasonRequiredError("Reason is required in approved mode")

    old_date = ms.planned_date
    if new_planned_date:
        ms.planned_date = new_planned_date
        ms.status = MgMilestoneStatus.RESCHEDULED
        ms.version += 1

    event_repo = EventRepository(db)
    await event_repo.log(
        mg_id=mg.mg_id,
        entity_type=MgEntityType.MILESTONE,
        entity_id=ms.milestone_id,
        event_type=MgEventType.RESCHEDULE if new_planned_date else MgEventType.UPDATE,
        field="planned_date" if new_planned_date else None,
        old_value={"planned_date": old_date.isoformat()} if new_planned_date else None,
        new_value={"planned_date": new_planned_date.isoformat()} if new_planned_date else None,
        reason=reason,
        actor_id=user_id,
    )

    await db.commit()
    await db.refresh(ms)
    return ms


async def complete_milestone(
    db: AsyncSession,
    mg_id: UUID,
    milestone_id: UUID,
    user_id: int,
    token: Optional[str],
    actual_date: Optional[date] = None,
) -> MgMilestone:
    mg = await _get_mg(db, mg_id)

    if not mg.is_approved:
        raise DraftModeError("Cannot complete milestone in draft mode")

    from app.services.access_client import check_project_access
    access = await check_project_access(mg.project_id, user_id, "edit_mastergraphic", token)
    if not access.get("has_access"):
        raise MastergraphError("Access denied")

    ms_repo = MilestoneRepository(db)
    ms = await ms_repo.get_by_id(milestone_id)
    if not ms or ms.mg_id != mg_id:
        raise MastergraphError("Milestone not found")

    if ms.status == MgMilestoneStatus.COMPLETED:
        raise MastergraphError("Milestone already completed")

    all_ms = await ms_repo.list_by_mg(mg_id)
    for prev in all_ms:
        if prev.sort_order >= ms.sort_order:
            break
        if prev.status != MgMilestoneStatus.COMPLETED:
            raise MastergraphError(
                f"Previous milestone '{prev.abbreviation}' is not completed"
            )

    ms.status = MgMilestoneStatus.COMPLETED
    ms.actual_date = actual_date or date.today()
    ms.version += 1

    event_repo = EventRepository(db)
    await event_repo.log(
        mg_id=mg.mg_id,
        entity_type=MgEntityType.MILESTONE,
        entity_id=ms.milestone_id,
        event_type=MgEventType.COMPLETE,
        new_value={"actual_date": ms.actual_date.isoformat()},
        actor_id=user_id,
    )

    await db.commit()
    await db.refresh(ms)
    return ms
