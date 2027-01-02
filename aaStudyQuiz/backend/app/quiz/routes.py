"""Quiz creation, owner-only recovery and grading."""

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user_id
from app.config import settings
from app.db import get_db
from app.mastery.repository import list_for_user
from app.models.orm import QuizAttempt, utc_now
from app.quiz.repository import get_question_ids_by_category
from app.quiz.sampler_category import (
    build_pass_order,
)
from app.quiz.sampler_comprehensive import compute_sample_distribution, select_comprehensive_pool
from app.quiz.service import display, grade, next_available, owned_state, restore
from app.quiz.session_store import create_session
from app.quiz_attempts.repository import build_category_label
from app.redis_client import get_redis
from app.taxonomy.repository import list_categories

router = APIRouter(prefix="/quiz", tags=["quiz"])


class SessionCreate(BaseModel):
    mode: str  # 'category' | 'comprehensive'
    category_ids: list[uuid.UUID] | None = None  # required for mode='category'
    question_count: int = Field(20, ge=1, le=200)  # used for mode='comprehensive'


class QuestionOut(BaseModel):
    """Never includes is_correct - can't leak the answer before it's submitted."""

    id: str
    stem: str
    options: list[dict]  # [{id, text}] - is_correct stripped
    status: str


class SessionOut(BaseModel):
    session_id: str
    mode: str
    total_questions: int
    first_question: QuestionOut | None


class AnswerSubmit(BaseModel):
    question_id: uuid.UUID
    answer_option_id: str


class AnswerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    skipped: bool = False
    total_questions: int
    is_correct: bool | None
    correct_option_id: str
    explanation: str
    citation: dict
    status: str
    next_question: QuestionOut | None
    session_complete: bool


@router.post("/sessions", response_model=SessionOut, status_code=201)
async def start_session(
    body: SessionCreate,
    db: AsyncSession = Depends(get_db),
    redis_client=Depends(get_redis),
    user_id: str = Depends(get_current_user_id),
):
    metadata = {}
    question_categories: dict[str, str] = {}
    reserves = []

    if body.mode == "category":
        if not body.category_ids:
            raise HTTPException(status_code=422, detail="category_ids required for mode='category'")
        ids_by_category = await get_question_ids_by_category(db, body.category_ids, metadata=metadata)
        question_categories = {qid: cid for cid, qids in ids_by_category.items() for qid in qids}
        pass_order = build_pass_order(list(question_categories))

    elif body.mode == "comprehensive":
        all_categories = await list_categories(db)
        sub_categories = [c for c in all_categories if c.parent_id is not None]
        if not sub_categories:
            raise HTTPException(
                status_code=409, detail="no sub-categories seeded - run scripts/seed_taxonomy.py"
            )

        ids_by_category = await get_question_ids_by_category(db, metadata=metadata)
        pools = {str(c.id): ids_by_category.get(str(c.id), []) for c in sub_categories}

        mastery_records = await list_for_user(db, user_id)
        mastery_by_category = {
            str(r.sub_category_id): {
                "mastery_status": r.mastery_status,
                "retention_preference": r.retention_preference,
            }
            for r in mastery_records
        }

        distribution = compute_sample_distribution(
            [str(c.id) for c in sub_categories], mastery_by_category=mastery_by_category
        )
        special = {qid for qid, item in metadata.items() if item["special"]}
        if not any(distribution.values()):
            raise HTTPException(409, "All topics excluded. Change retention in Stats or choose a category.")
        pass_order = select_comprehensive_pool(
            distribution,
            pools,
            body.question_count,
            special=special,
            cap=settings.all_none_of_above_max_share,
        )
        chosen = set(pass_order)
        reserves = select_comprehensive_pool(
            distribution,
            {cid: [q for q in pool if q not in chosen and q not in special] for cid, pool in pools.items()},
            body.question_count,
        )
    else:
        raise HTTPException(status_code=422, detail=f"unknown mode '{body.mode}'")

    original_pool = {qid: metadata[qid] for qid in pass_order}
    first_question = await next_available(db, pass_order, [], reserves)
    if first_question is None:
        raise HTTPException(status_code=409, detail="no questions available for the requested scope")

    session_id = str(uuid.uuid4())
    ids = sorted(set(question_categories.values()))
    names = {str(c.id): c.name for c in await list_categories(db)} if ids else {}
    db.add(
        QuizAttempt(
            id=uuid.UUID(session_id),
            user_id=uuid.UUID(user_id),
            started_at=utc_now(),
            completed_at=None,
            mode=body.mode,
            category_ids=[uuid.UUID(i) for i in ids],
            category_label=build_category_label(ids, names),
            original_pool=original_pool,
            total_questions=0,
            correct_count=0,
            original_total=0,
            original_correct=0,
        )
    )
    first = display(first_question)
    await create_session(
        redis_client,
        session_id,
        user_id=user_id,
        mode=body.mode,
        pass_order=pass_order,
        current_version=first_question.version,
        current=first,
        reserves=reserves,
        question_categories=question_categories,
    )

    return SessionOut(
        session_id=session_id,
        mode=body.mode,
        total_questions=len(pass_order),
        first_question=first,
    )


@router.post("/sessions/{session_id}/answers", response_model=AnswerOut)
async def submit_answer(
    session_id: str,
    body: AnswerSubmit,
    db: AsyncSession = Depends(get_db),
    redis_client=Depends(get_redis),
    user_id: str = Depends(get_current_user_id),
):
    return AnswerOut(**await grade(db, redis_client, session_id, user_id, body))


@router.get("/sessions/{session_id}")
async def resume(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    store=Depends(get_redis),
    user_id: str = Depends(get_current_user_id),
):
    return await restore(db, store, session_id, user_id)


@router.delete("/sessions/{session_id}", status_code=204)
async def exit_session(
    session_id: str,
    db: AsyncSession = Depends(get_db),
    store=Depends(get_redis),
    user_id: str = Depends(get_current_user_id),
):
    await owned_state(store, session_id, user_id)
    await db.execute(
        text("DELETE FROM active_quiz_session WHERE session_key=:key"), {"key": "quiz_session:" + session_id}
    )
    await db.commit()
