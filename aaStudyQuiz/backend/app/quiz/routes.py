"""
Quiz routes (T042). POST /quiz/sessions starts a session (category or
comprehensive mode) and returns the first question. POST
/quiz/sessions/{id}/answers records an answer and returns the evaluation
plus the next question (or a session-complete signal).

Mastery weighting (T052) is fully wired in: comprehensive-mode sessions
fetch the user's real MasteryRecord rows and pass them to
compute_sample_distribution instead of an empty dict, and category-mode
sessions track a full pass through each selected sub-category's pool
(session_store's question_categories) so
that completing one calls mastery.repository.record_pass_result, which
runs the T050 evaluator and updates mastery_status for future sessions.
Comprehensive mode intentionally never triggers pass evaluation itself -
it samples a subset of each category's pool (sampler_comprehensive), not
the full pool, so "a full pass" isn't a coherent event there; it only
consumes mastery data, category mode is what produces it.
"""

import random
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user_id
from app.db import get_db
from app.mastery.repository import list_for_user, record_pass_result
from app.presentations import citation_for
from app.quiz.answer_evaluation import evaluate_answer
from app.quiz.repository import get_question, get_question_ids_by_category
from app.quiz.sampler_category import (
    build_pass_order,
    correct_count_for_category,
    full_pass_complete_for_category,
    next_unserved_question,
    pass_was_perfect_for_category,
)
from app.quiz.sampler_comprehensive import compute_sample_distribution, select_comprehensive_pool
from app.quiz.session_store import add_answer, create_session, get_session, save_session
from app.quiz_attempts.repository import build_category_label, record_attempt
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


def _to_question_out(question) -> QuestionOut:
    # Stored option order isn't randomized (the LLM tends to put the
    # correct option first) - shuffle display order per-fetch so the same
    # question doesn't always show the answer in the same position.
    # Options carry their own "id", not array position, so this is purely
    # a display concern - answer submission and evaluation are unaffected.
    options = [{"id": o["id"], "text": o["text"]} for o in question.options]
    random.shuffle(options)
    return QuestionOut(
        id=str(question.id),
        stem=question.stem,
        options=options,
        status=question.status,
    )


def _withdraw(order, reserves, qid):
    # Keep the original category membership so a partial pass cannot award mastery.
    order.remove(qid)
    if reserves:
        order.append(reserves.pop())


async def _next_available(db, order, served, reserves):
    while (qid := next_unserved_question(order, served)) is not None:
        row = await get_question(db, uuid.UUID(qid))
        if row is not None:
            return row
        _withdraw(order, reserves, qid)
    return None


@router.post("/sessions", response_model=SessionOut, status_code=201)
async def start_session(
    body: SessionCreate,
    db: AsyncSession = Depends(get_db),
    redis_client=Depends(get_redis),
    user_id: str = Depends(get_current_user_id),
):
    question_categories: dict[str, str] = {}
    reserves = []

    if body.mode == "category":
        if not body.category_ids:
            raise HTTPException(status_code=422, detail="category_ids required for mode='category'")
        ids_by_category = await get_question_ids_by_category(db, body.category_ids)
        question_categories = {qid: cid for cid, qids in ids_by_category.items() for qid in qids}
        pass_order = build_pass_order(list(question_categories))

    elif body.mode == "comprehensive":
        all_categories = await list_categories(db)
        sub_categories = [c for c in all_categories if c.parent_id is not None]
        if not sub_categories:
            raise HTTPException(
                status_code=409, detail="no sub-categories seeded - run scripts/seed_taxonomy.py"
            )

        ids_by_category = await get_question_ids_by_category(db)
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
        pass_order = select_comprehensive_pool(distribution, pools, total_count=body.question_count)

        chosen = set(pass_order)
        reserves = [
            qid
            for cid, pool in pools.items()
            if distribution.get(cid, 0) > 0
            for qid in pool
            if qid not in chosen
        ]
        random.shuffle(reserves)

    else:
        raise HTTPException(status_code=422, detail=f"unknown mode '{body.mode}'")

    first_question = await _next_available(db, pass_order, [], reserves)
    if first_question is None:
        raise HTTPException(
            status_code=409, detail="no questions available for the requested scope"
        )

    session_id = str(uuid.uuid4())
    await create_session(
        redis_client,
        session_id,
        user_id=user_id,
        mode=body.mode,
        pass_order=pass_order,
        current_version=first_question.version,
        reserves=reserves,
        question_categories=question_categories,
    )

    return SessionOut(
        session_id=session_id,
        mode=body.mode,
        total_questions=len(pass_order),
        first_question=_to_question_out(first_question),
    )


@router.post("/sessions/{session_id}/answers", response_model=AnswerOut)
async def submit_answer(
    session_id: str,
    body: AnswerSubmit,
    db: AsyncSession = Depends(get_db),
    redis_client=Depends(get_redis),
    user_id: str = Depends(get_current_user_id),
):
    state = await get_session(redis_client, session_id)
    if state is None or state["user_id"] != user_id:
        raise HTTPException(
            status_code=404, detail="no active session with that id (may have expired on app exit)"
        )

    question_id = str(body.question_id)
    if question_id not in state["pass_order"]:
        raise HTTPException(status_code=409, detail="that question is not part of this session")
    # shortcut: two simultaneous submits of one question can both pass this check.
    # The quiz page disables its button while submitting, so only a hand-made client can do it.
    if question_id in state["questions_served"]:
        raise HTTPException(
            status_code=409, detail="that question was already answered in this session"
        )

    if question_id != next_unserved_question(state["pass_order"], state["questions_served"]):
        raise HTTPException(status_code=409, detail="Answer the current question first")
    question = await get_question(db, body.question_id)
    reserves = state.setdefault("reserves", [])
    skipped = question is None or question.version != state.get("current_version")
    if skipped:
        _withdraw(state["pass_order"], reserves, question_id)
    else:
        try:
            result = evaluate_answer(question, body.answer_option_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        citation = await citation_for(db, result.citation, user_id, question.id)
        add_answer(state, question_id, body.answer_option_id, is_correct=result.is_correct)

        if state["mode"] == "category":
            sub_category_id = state["question_categories"].get(question_id)
            if sub_category_id is not None and full_pass_complete_for_category(
                state["question_categories"], sub_category_id, state["questions_served"]
            ):
                pool_size = sum(
                    1 for cat in state["question_categories"].values() if cat == sub_category_id
                )
                perfect = pass_was_perfect_for_category(
                    state["question_categories"], sub_category_id, state["answers"]
                )
                correct_in_pass = correct_count_for_category(
                    state["question_categories"], sub_category_id, state["answers"]
                )
                await record_pass_result(
                    db,
                    user_id=user_id,
                    sub_category_id=uuid.UUID(sub_category_id),
                    pass_was_perfect=perfect,
                    questions_in_pass=pool_size,
                    correct_in_pass=correct_in_pass,
                )

        state["answers"][-1]["version"] = question.version

    following = await _next_available(db, state["pass_order"], state["questions_served"], reserves)
    state["current_version"] = following.version if following else None
    if following is None and state["answers"]:
        category_ids = (
            sorted(set(state["question_categories"].values()))
            if state["mode"] == "category"
            else []
        )
        names_by_id: dict[str, str] = {}
        if category_ids:
            names_by_id = {str(c.id): c.name for c in await list_categories(db)}
        await record_attempt(
            db,
            user_id=user_id,
            mode=state["mode"],
            category_ids=[uuid.UUID(cid) for cid in category_ids],
            category_label=build_category_label(category_ids, names_by_id),
            total_questions=len(state["pass_order"]),
            correct_count=sum(1 for a in state["answers"] if a["is_correct"]),
        )

    # Saved last: if a database write above fails, the answer isn't recorded and a retry works.
    await save_session(redis_client, state)

    return AnswerOut(
        skipped=skipped,
        total_questions=len(state["pass_order"]),
        is_correct=None if skipped else result.is_correct,
        correct_option_id="" if skipped else result.correct_option_id,
        explanation="" if skipped else result.explanation,
        citation={} if skipped else citation,
        status="withdrawn" if skipped else result.status,
        next_question=_to_question_out(following) if following else None,
        session_complete=following is None,
    )
