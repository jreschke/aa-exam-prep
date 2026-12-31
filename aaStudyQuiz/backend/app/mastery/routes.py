"""
Mastery routes (T053). NFR-003: a user can view and reset (export/delete)
their own long-term mastery stats. Scoped to the authenticated user only -
`user_id` in the path must match the resolved JWT subject, otherwise 403
(no admin/cross-user read implemented here, consistent with app.auth only
resolving identity, not role).

Also exposes the FR-015a retention-preference toggle (T058's UI control) -
app.mastery.repository.set_retention_preference already existed from T051
but wasn't reachable over HTTP until now.
"""
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user_id
from app.db import get_db
from app.mastery.repository import delete_for_user, list_for_user, set_retention_preference

router = APIRouter(prefix="/users/{user_id}/mastery", tags=["mastery"])


class MasteryRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    sub_category_id: uuid.UUID
    attempts: int
    correct_count: int
    consecutive_full_passes: int
    mastery_status: str
    retention_preference: str


class RetentionPreferenceUpdate(BaseModel):
    preference: Literal["reduced_rate", "excluded"]


def _require_self(user_id: str, current_user_id: str) -> None:
    if user_id != current_user_id:
        raise HTTPException(status_code=403, detail="cannot access another user's mastery records")


@router.get("", response_model=list[MasteryRecordOut])
async def get_mastery(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
):
    _require_self(user_id, current_user_id)
    return await list_for_user(db, user_id)


@router.delete("", status_code=204)
async def delete_mastery(
    user_id: str,
    db: AsyncSession = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
):
    _require_self(user_id, current_user_id)
    await delete_for_user(db, user_id)


@router.patch("/{sub_category_id}/retention", response_model=MasteryRecordOut)
async def update_retention_preference(
    user_id: str,
    sub_category_id: uuid.UUID,
    body: RetentionPreferenceUpdate,
    db: AsyncSession = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
):
    _require_self(user_id, current_user_id)
    return await set_retention_preference(
        db, user_id=user_id, sub_category_id=sub_category_id, preference=body.preference
    )
