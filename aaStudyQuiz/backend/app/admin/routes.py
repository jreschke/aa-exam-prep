"""
Admin review routes, for the frontend's /admin page. Resolving a dispute still
goes through POST /disputes/{id}/resolve; this only adds what the page needs to
list and to hide or restore questions.
"""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.admin.repository import (
    hide_question,
    is_hidden_by_admin,
    list_flagged_by,
    list_open_disputes,
    restore_question,
)
from app.auth import require_admin
from app.db import get_db

router = APIRouter(prefix="/admin", tags=["admin"])


class ReviewQuestionOut(BaseModel):
    id: uuid.UUID
    stem: str
    options: list[dict]  # includes is_correct: admins need to see the marked answer
    explanation: str
    citation: dict
    status: str
    hidden_by_admin: bool


class OpenDisputeOut(BaseModel):
    id: uuid.UUID
    claimed_error: str
    user_source: str
    created_at: datetime
    question: ReviewQuestionOut


class FlaggedQuestionOut(BaseModel):
    flagged_at: datetime
    is_administrative: bool
    has_incorrect_answer: bool
    question: ReviewQuestionOut


def _review_question(question) -> ReviewQuestionOut:
    return ReviewQuestionOut(
        id=question.id,
        stem=question.stem,
        options=question.options,
        explanation=question.explanation,
        citation=question.citation,
        status=question.status,
        hidden_by_admin=is_hidden_by_admin(question),
    )


@router.get("/disputes", response_model=list[OpenDisputeOut])
async def open_disputes(db: AsyncSession = Depends(get_db), _admin: str = Depends(require_admin)):
    rows = []
    for dispute, question in await list_open_disputes(db):
        displayed = _review_question(question)
        if dispute.question_version and dispute.question_version != question.version:
            old = await db.scalar(
                text("SELECT snapshot FROM question_revision WHERE question_id=:q AND version=:v"),
                {"q": question.id, "v": dispute.question_version},
            )
            displayed = displayed.model_copy(
                update={k: old[k] for k in ("stem", "options", "explanation", "citation")}
            )
        rows.append(
            OpenDisputeOut(
                id=dispute.id,
                claimed_error=dispute.claimed_error,
                user_source=dispute.user_source,
                created_at=dispute.created_at,
                question=displayed,
            )
        )
    return rows


@router.get("/flagged-questions", response_model=list[FlaggedQuestionOut])
async def flagged_questions(db: AsyncSession = Depends(get_db), admin_id: str = Depends(require_admin)):
    return [
        FlaggedQuestionOut(
            flagged_at=evaluation.created_at,
            is_administrative=evaluation.is_administrative,
            has_incorrect_answer=evaluation.has_incorrect_answer,
            question=_review_question(question),
        )
        for question, evaluation in await list_flagged_by(db, admin_id)
    ]


@router.post("/questions/{question_id}/hide", response_model=ReviewQuestionOut)
async def hide(
    question_id: uuid.UUID, db: AsyncSession = Depends(get_db), _admin: str = Depends(require_admin)
):
    try:
        return _review_question(await hide_question(db, question_id, reason="hidden by admin"))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/questions/{question_id}/restore", response_model=ReviewQuestionOut)
async def restore(
    question_id: uuid.UUID, db: AsyncSession = Depends(get_db), _admin: str = Depends(require_admin)
):
    try:
        return _review_question(await restore_question(db, question_id))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/review-coverage")
async def review_coverage(db: AsyncSession = Depends(get_db), _admin: str = Depends(require_admin)):
    from sqlalchemy import func, select

    from app.models.orm import Question, TaxonomyCategory
    from app.quiz.repository import eligible

    state = Question.review_state
    stmt = (
        select(
            TaxonomyCategory.name.label("topic"),
            func.count().label("total"),
            func.count().filter(eligible()).label("available"),
            func.count().filter(state.in_(["legacy", "pending"])).label("pending"),
            func.count().filter(state.in_(["passed", "human"])).label("passed"),
            func.count().filter(state == "held").label("held"),
            func.count().filter(Question.status == "excluded").label("excluded"),
            func.count()
            .filter(Question.generation_metadata["fixed_by_model"].as_string().is_not(None))
            .label("corrected"),
        )
        .join(Question, Question.taxonomy_category_id == TaxonomyCategory.id)
        .group_by(TaxonomyCategory.id)
        .order_by(TaxonomyCategory.name)
    )
    return [dict(row) for row in (await db.execute(stmt)).mappings()]
