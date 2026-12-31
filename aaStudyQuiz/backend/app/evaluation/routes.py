"""
Rating routes. POST /questions/{id}/ratings lets a user submit optional,
lightweight quality flags for a question from the post-answer quiz screen -
does not trigger the dispute flow (see DisputeCreate for the full,
required-detail report path). A student's flags are feedback only. An admin's
"administrative" or "incorrect answer" flag also hides the question from new
quizzes, reversibly (see app/admin/repository.py). See
migrations/010_question_evaluation.sql for the shared human/model rubric.
"""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.repository import hide_question
from app.auth import get_current_user_id, is_admin
from app.db import get_db
from app.evaluation.repository import create_evaluation
from app.models.schemas import RatingCreate

router = APIRouter(prefix="/questions", tags=["evaluation"])


class RatingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    question_id: uuid.UUID
    source: str
    is_administrative: bool
    has_incorrect_answer: bool
    too_easy: bool
    poorly_written: bool
    quality_score: int | None
    question_hidden: bool = False


@router.post("/{question_id}/ratings", response_model=RatingOut, status_code=201)
async def submit_rating(
    question_id: uuid.UUID,
    body: RatingCreate,
    db: AsyncSession = Depends(get_db),
    user_id: str = Depends(get_current_user_id),
):
    try:
        evaluation = await create_evaluation(
            db,
            question_id=question_id,
            source="human",
            user_id=uuid.UUID(user_id),
            **body.model_dump(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    out = RatingOut.model_validate(evaluation)
    if is_admin(user_id) and (body.is_administrative or body.has_incorrect_answer):
        reason = "administrative content" if body.is_administrative else "incorrect answer"
        question = await hide_question(db, question_id, reason=f"admin flagged: {reason}")
        out.question_hidden = question.status == "excluded"
    return out
