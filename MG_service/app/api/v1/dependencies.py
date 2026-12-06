# app/api/v1/dependencies.py
import logging
from typing import Optional
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.services import mastergraph_service as mgsvc

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Dependencies"])


def _user_id(request: Request) -> int:
    uid = request.headers.get("X-User-ID")
    if not uid:
        raise HTTPException(401, "Missing X-User-ID")
    return int(uid)


def _token(request: Request) -> Optional[str]:
    auth = request.headers.get("Authorization")
    return auth.removeprefix("Bearer ").strip() if auth else None


class CreateDependencyRequest(BaseModel):
    predecessor_id: str
    successor_id: str


@router.post("/{mg_id}/dependencies", status_code=201)
async def create_dependency(mg_id: UUID, data: CreateDependencyRequest, request: Request, db: AsyncSession = Depends(get_db)):
    user_id = _user_id(request)
    token = _token(request)
    try:
        dep = await mgsvc.create_dependency(
            db, mg_id, user_id, token,
            predecessor_id=UUID(data.predecessor_id),
            successor_id=UUID(data.successor_id),
        )
    except mgsvc.MastergraphError as e:
        raise HTTPException(400, str(e))
    return {"dep_id": str(dep.dep_id), "version": dep.version}


@router.delete("/{mg_id}/dependencies/{dep_id}", status_code=204)
async def delete_dependency(mg_id: UUID, dep_id: UUID, request: Request, db: AsyncSession = Depends(get_db)):
    user_id = _user_id(request)
    token = _token(request)
    try:
        await mgsvc.delete_dependency(db, mg_id, dep_id, user_id, token)
    except mgsvc.MastergraphError as e:
        raise HTTPException(400, str(e))
    return None
