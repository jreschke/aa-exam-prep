"""
Read-only endpoint for a user's recent quiz history, backing the Home
screen's "recent activity" section. Ownership is scoped the same way
app.mastery.routes does it - reuse _require_self rather than redefining it.
"""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user_id
from app.db import get_db
from app.mastery.routes import _require_self
from app.quiz_attempts.repository import history, list_recent_for_user

router = APIRouter(prefix="/users/{user_id}/quiz-attempts", tags=["quiz-attempts"])


class QuizAttemptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    mode: str
    category_ids: list[uuid.UUID]
    category_label: str
    total_questions: int
    correct_count: int
    completed_at: datetime
    started_at: datetime | None = None
    adjusted_at: datetime | None = None
    original_total: int | None = None
    original_correct: int | None = None


@router.get("", response_model=list[QuizAttemptOut])
async def get_quiz_attempts(
    user_id: str,
    limit: int = Query(20, ge=1, le=10000),
    db: AsyncSession = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
):
    _require_self(user_id, current_user_id)
    return await list_recent_for_user(db, user_id, limit=limit)


@router.get("/history")
async def get_history(
    user_id: str,
    offset: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user_id: str = Depends(get_current_user_id),
):
    _require_self(user_id, current_user_id)
    rows = await history(db, user_id, offset, limit + 1)
    return {"items": [dict(row) for row in rows[:limit]], "more": len(rows) > limit}
