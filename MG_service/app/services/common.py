# app/services/common.py
# Общие исключения и хелперы. Вынесено из mastergraph_service
# для разрыва циклического импорта (mastergraph_service <-> task_service).

from typing import Optional
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.mastergraph import Mastergraph


class MastergraphError(Exception):
    pass


class NotCveError(MastergraphError):
    pass


class AlreadyApprovedError(MastergraphError):
    pass


class FirstMilestoneCompletedError(MastergraphError):
    pass


class DraftModeError(MastergraphError):
    pass


class ReasonRequiredError(MastergraphError):
    pass


async def _get_mg(db: AsyncSession, mg_id: UUID) -> Mastergraph:
    result = await db.execute(
        select(Mastergraph).where(Mastergraph.mg_id == mg_id, Mastergraph.is_deleted == False)
    )
    mg = result.scalar_one_or_none()
    if not mg:
        raise MastergraphError("Mastergraph not found")
    return mg


async def _is_cve(db: AsyncSession, mg: Mastergraph, user_id: int, token: Optional[str]) -> bool:
    from app.services.access_client import check_project_access
    access = await check_project_access(mg.project_id, user_id, "edit_mastergraphic", token)
    if not access.get("has_access"):
        return False
    role = access.get("role")
    if role and role != "chief_engineer":
        return False
    return True
