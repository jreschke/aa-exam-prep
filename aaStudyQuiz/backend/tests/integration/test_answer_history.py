import asyncio
import os
import uuid
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.disputes.repository import create_dispute
from app.disputes.resolution import apply_pipeline_correction
from app.mastery.repository import delete_for_user, list_for_user
from app.models.orm import Question, TaxonomyCategory
from app.quiz.routes import AnswerSubmit, SessionCreate, resume, start_session, submit_answer
from app.quiz_attempts.repository import history, invalidate_revision, list_recent_for_user
from app.quiz_attempts.routes import get_history
from app.redis_client import PostgresSessions

pytestmark = pytest.mark.skipif("DATABASE_URL" not in os.environ, reason="requires Postgres")


async def pool(db, approve, n=1):
    parent = TaxonomyCategory(name=str(uuid.uuid4()), version=1)
    db.add(parent)
    await db.flush()
    topic = TaxonomyCategory(name=str(uuid.uuid4()), version=1, parent_id=parent.id)
    db.add(topic)
    await db.flush()
    questions = []
    for idx in range(n):
        q = Question(
            stem=f"Original {idx}",
            options=[dict(id=k, text=k, is_correct=k == "A") for k in "ABCD"],
            taxonomy_category_id=topic.id,
            citation={"locator": "page 2"},
            explanation="Original explanation",
            generation_metadata={"model": "test"},
        )
        db.add(q)
        await db.flush()
        await approve(q)
        questions.append(q)
    return topic, questions


async def start(db, uid, topic, mode="category"):
    return await start_session(
        SessionCreate(mode=mode, category_ids=[topic.id], question_count=1), db, PostgresSessions(db), uid
    )


async def answer(db, uid, sid, qid, choice="A"):
    return await submit_answer(
        sid, AnswerSubmit(question_id=qid, answer_option_id=choice), db, PostgresSessions(db), uid
    )


@pytest.mark.parametrize("removed, expected", [(0, 18), (2, 17)])
async def test_score_adjustments_and_history(db_session, approve_revision, removed, expected):
    db = db_session
    uid = str(uuid.uuid4())
    topic, _ = await pool(db, approve_revision, 20)
    session = await start(db, uid, topic)
    current = session.first_question
    order = []
    while current:
        order.append(uuid.UUID(current.id))
        response = await answer(db, uid, session.session_id, current.id, "B" if len(order) <= 2 else "A")
        current = response.next_question
    assert len(order) == 20
    await invalidate_revision(db, order[removed], 1, "Error")
    await invalidate_revision(db, order[removed], 1, "Duplicate")
    await db.commit()
    item = (await history(db, uid, 0, 1))[0]
    assert (item.original_correct, item.original_total) == (18, 20)
    assert (item.correct_count, item.total_questions) == (expected, 19)
    assert item.answers[removed]["reason"] == "Error"
    assert item.answers[0]["selected"] == "B"
    assert [o["id"] for o in item.answers[0]["options"]] == [o["id"] for o in session.first_question.options]
    for qid in order:
        await invalidate_revision(db, qid, 1, "Error")
    await db.commit()
    attempt = (await list_recent_for_user(db, uid))[0]
    assert (attempt.correct_count, attempt.total_questions) == (0, 0)
    record = (await list_for_user(db, uid))[0]
    assert record.attempts == record.correct_count == record.consecutive_full_passes == 0


async def test_version_specific_replay_and_mixed_miss(db_session, approve_revision, monkeypatch):
    db = db_session
    uid = str(uuid.uuid4())
    topic, (q,) = await pool(db, approve_revision)
    monkeypatch.setattr("app.quiz.routes.list_categories", AsyncMock(return_value=[topic]))
    for mode in ["category", "comprehensive", "category"]:
        if mode == "comprehensive":
            q.stem = "Edited"
            await db.commit()
            await approve_revision(q)
        session = await start(db, uid, topic, mode)
        await answer(db, uid, session.session_id, q.id, "B" if mode == "comprehensive" else "A")
        if mode == "comprehensive":
            assert (await list_for_user(db, uid))[0].consecutive_full_passes == 0
            dispute = await create_dispute(
                db, question_id=q.id, user_id=uid, claimed_error="wrong", user_source="evidence"
            )
            q.stem = "Corrected"
            await db.commit()
            await approve_revision(q)
            # Resolve the dispute after the new revision exists.
            assert (await history(db, uid, 0, 1))[0].total_questions == 1
            await apply_pipeline_correction(db, dispute.id, changed_component="prompt", description="fixed")
            assert (await list_for_user(db, uid))[0].consecutive_full_passes == 1
    record = (await list_for_user(db, uid))[0]
    assert record.mastery_status == "mastered" and record.attempts == 2
    items = await history(db, uid, 0, 10)
    assert [row.total_questions for row in items] == [1, 0, 1]
    assert [row.answers[0]["stem"] for row in items] == ["Corrected", "Edited", "Original 0"]


async def test_simultaneous_answer_and_conflict(db_session, approve_revision):
    db = db_session
    uid = str(uuid.uuid4())
    topic, (q,) = await pool(db, approve_revision)
    sid = (await start(db, uid, topic)).session_id

    async def send():
        async with AsyncSession(db.bind, expire_on_commit=False) as conn:
            return await answer(conn, uid, sid, q.id)

    a, b = await asyncio.gather(send(), send())
    assert a == b
    assert (await answer(db, uid, sid, q.id)) == a
    with pytest.raises(HTTPException) as err:
        await answer(db, uid, sid, q.id, "B")
    assert err.value.status_code == 409
    assert (await list_for_user(db, uid))[0].attempts == 1
    assert len((await history(db, uid, 0, 1))[0].answers) == 1


async def test_failure_refresh_reset_and_isolation(db_session, approve_revision, monkeypatch):
    db = db_session
    uid, other = str(uuid.uuid4()), str(uuid.uuid4())
    topic, _ = await pool(db, approve_revision, 2)
    other_sid = (await start(db, other, topic)).session_id
    session = await start(db, uid, topic)
    sid = session.session_id
    qid = session.first_question.id
    with monkeypatch.context() as patch:
        patch.setattr("app.quiz.service.save_session", AsyncMock(side_effect=RuntimeError("failure")))
        with pytest.raises(RuntimeError):
            await answer(db, uid, sid, qid)
    await db.rollback()
    assert not (await history(db, uid, 0, 1))[0].answers
    assert await list_for_user(db, uid) == []
    result = await answer(db, uid, sid, qid)
    saved = await resume(sid, db, PostgresSessions(db), uid)
    assert saved["feedback"]["question"] == session.first_question.model_dump()
    assert saved["currentQuestion"] == result.next_question.model_dump()
    assert not await list_recent_for_user(db, uid)
    assert len((await history(db, uid, 0, 1))[0].answers) == 1
    with pytest.raises(HTTPException):
        await resume(sid, db, PostgresSessions(db), other)
    with pytest.raises(HTTPException):
        await get_history(uid, 0, 10, db, other)
    await delete_for_user(db, uid)
    with pytest.raises(HTTPException):
        await answer(db, uid, sid, qid)
    assert not await history(db, uid, 0, 10)
    assert (await resume(other_sid, db, PostgresSessions(db), other))["answeredCount"] == 0


async def test_history_past_ten_thousand(db_session):
    uid = str(uuid.uuid4())
    await db_session.execute(
        text("""
        INSERT INTO quiz_attempt(user_id,mode,category_label,total_questions,correct_count)
        SELECT :uid,'category','Summary',1,1 FROM generate_series(1,10001)
    """),
        {"uid": uuid.UUID(uid)},
    )
    page = await get_history(uid, 10000, 100, db_session, uid)
    assert not page["more"] and len(page["items"]) == 1
    assert page["items"][0]["answers"] == []


async def test_legacy_baseline_and_retention_survive_adjustment(db_session, approve_revision):
    from app.mastery.repository import record_pass_result, set_retention_preference
    from app.quiz_attempts.repository import record_attempt

    db = db_session
    uid = str(uuid.uuid4())
    topic, (q,) = await pool(db, approve_revision)
    await record_pass_result(
        db,
        user_id=uid,
        sub_category_id=topic.id,
        pass_was_perfect=True,
        questions_in_pass=4,
        correct_in_pass=4,
    )
    await set_retention_preference(db, user_id=uid, sub_category_id=topic.id, preference="excluded")
    await record_attempt(
        db,
        user_id=uid,
        mode="category",
        category_ids=[topic.id],
        category_label="Old result",
        total_questions=4,
        correct_count=4,
    )
    session = await start(db, uid, topic)
    await answer(db, uid, session.session_id, q.id, "B")
    assert (await list_for_user(db, uid))[0].consecutive_full_passes == 0
    await invalidate_revision(db, q.id, 1, "Invalid question")
    await db.commit()
    progress = (await list_for_user(db, uid))[0]
    assert (progress.attempts, progress.correct_count, progress.consecutive_full_passes) == (4, 4, 1)
    assert progress.retention_preference == "excluded"
    assert (await history(db, uid, 0, 10))[1].total_questions == 4
    restored = await resume(session.session_id, db, PostgresSessions(db), uid)
    assert restored["feedback"]["result"]["skipped"]


async def test_mixed_miss_ends_streak_and_invalidating_it_restores_mastery(
    db_session, approve_revision, monkeypatch
):
    db = db_session
    uid = str(uuid.uuid4())
    topic, (q,) = await pool(db, approve_revision)
    monkeypatch.setattr("app.quiz.routes.list_categories", AsyncMock(return_value=[topic]))
    for mode in ["category", "comprehensive", "category"]:
        q.stem = uuid.uuid4().hex
        await db.commit()
        await approve_revision(q)
        sid = (await start(db, uid, topic, mode)).session_id
        await answer(db, uid, sid, q.id, "B" if mode == "comprehensive" else "A")
        if mode == "comprehensive":
            mixed = sid
    assert (await list_for_user(db, uid))[0].consecutive_full_passes == 1
    dispute = await create_dispute(
        db, question_id=q.id, user_id=uid, attempt_id=mixed, claimed_error="x", user_source="y"
    )
    assert dispute.question_version == 3
    await apply_pipeline_correction(db, dispute.id, changed_component="prompt", description="invalid")
    progress = (await list_for_user(db, uid))[0]
    assert progress.mastery_status == "mastered"
    assert progress.attempts == 2 and progress.consecutive_full_passes == 2


async def test_shortened_pass_requires_confirmed_invalid_version(db_session, approve_revision):
    db = db_session
    user = str(uuid.uuid4())
    topic, questions = await pool(db, approve_revision, 2)
    session = await start(db, user, topic)
    unused = next(q for q in questions if str(q.id) != session.first_question.id)
    unused.status = "excluded"
    await db.commit()
    result = await answer(db, user, session.session_id, session.first_question.id)
    assert result.session_complete
    assert (await list_for_user(db, user))[0].consecutive_full_passes == 0
    await invalidate_revision(db, unused.id, 1, "Invalid")
    await db.commit()
    assert (await list_for_user(db, user))[0].consecutive_full_passes == 1
