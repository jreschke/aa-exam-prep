"""
Admin review against real Postgres: hiding and restoring questions, the
admin's flag list, and open disputes. Requires a live Postgres instance -
skips cleanly without one.
"""
import os
import uuid

import pytest

from app.admin.repository import (
    ADMIN_HOLD_KEY,
    hide_question,
    list_flagged_by,
    list_open_disputes,
    restore_question,
)
from app.disputes.repository import create_dispute
from app.disputes.resolution import reject_dispute
from app.evaluation.repository import create_evaluation
from app.evaluation.routes import submit_rating
from app.models.orm import Question, TaxonomyCategory
from app.models.schemas import RatingCreate
from app.quiz.repository import get_question_ids_by_category

pytestmark = pytest.mark.skipif("DATABASE_URL" not in os.environ, reason="requires a live Postgres instance")


async def _question(db, status="confirmed", metadata=None) -> Question:
    category = TaxonomyCategory(name=f"Admin {uuid.uuid4()}", version=1)
    db.add(category)
    await db.flush()
    question = Question(
        stem="Agenda for today?",
        options=[{"id": "a", "text": "A", "is_correct": True}, {"id": "b", "text": "B", "is_correct": False}],
        explanation="Because.",
        citation={"source_resource_id": str(uuid.uuid4()), "locator": "page 1"},
        taxonomy_category_id=category.id,
        status=status,
        generation_metadata=metadata or {"model": "m"},
    )
    db.add(question)
    await db.commit()
    return question


async def _servable(db, question) -> bool:
    pool = await get_question_ids_by_category(db, [question.taxonomy_category_id])
    return str(question.id) in pool.get(str(question.taxonomy_category_id), [])


async def test_hide_then_restore_puts_back_the_exact_previous_status(db_session, approve_revision):
    question = await _question(db_session, status="confirmed")

    await approve_revision(question)
    await hide_question(db_session, question.id, reason="admin flagged")
    await db_session.refresh(question)
    assert question.status == "excluded"
    assert not await _servable(db_session, question)

    await restore_question(db_session, question.id)
    await db_session.refresh(question)
    assert question.status == "confirmed"
    assert ADMIN_HOLD_KEY not in question.generation_metadata
    assert await _servable(db_session, question)


async def test_restore_never_revives_a_question_excluded_for_another_reason(db_session):
    question = await _question(db_session, status="excluded", metadata={"citation_hold": {"previous_status": "warned"}})

    await hide_question(db_session, question.id, reason="admin flagged")
    await db_session.refresh(question)
    assert ADMIN_HOLD_KEY not in question.generation_metadata  # not shown as "hidden by you"

    await restore_question(db_session, question.id)
    await db_session.refresh(question)
    assert question.status == "excluded"
    assert question.generation_metadata["citation_hold"] == {"previous_status": "warned"}


async def test_unknown_question_is_an_error(db_session):
    with pytest.raises(ValueError):
        await hide_question(db_session, uuid.uuid4(), reason="x")
    with pytest.raises(ValueError):
        await restore_question(db_session, uuid.uuid4())


async def test_admin_rating_hides_the_question_and_a_students_does_not(db_session, monkeypatch):
    admin_id, student_id = str(uuid.uuid4()), str(uuid.uuid4())
    monkeypatch.setattr("app.config.settings.admin_user_ids", admin_id)
    student_flagged = await _question(db_session)
    admin_flagged = await _question(db_session)

    student_reply = await submit_rating(
        student_flagged.id, RatingCreate(is_administrative=True), db=db_session, user_id=student_id
    )
    admin_reply = await submit_rating(
        admin_flagged.id, RatingCreate(is_administrative=True), db=db_session, user_id=admin_id
    )

    await db_session.refresh(student_flagged)
    await db_session.refresh(admin_flagged)
    assert (student_reply.question_hidden, student_flagged.status) == (False, "confirmed")
    assert (admin_reply.question_hidden, admin_flagged.status) == (True, "excluded")


async def test_flag_list_shows_only_my_serious_flags_once_per_question(db_session):
    me, someone_else = uuid.uuid4(), uuid.uuid4()
    flagged_twice = await _question(db_session)
    too_easy_only = await _question(db_session)
    theirs = await _question(db_session)
    for question, user, flags in [
        (flagged_twice, me, {"is_administrative": True}),
        (flagged_twice, me, {"has_incorrect_answer": True}),
        (too_easy_only, me, {"too_easy": True}),
        (theirs, someone_else, {"is_administrative": True}),
    ]:
        await create_evaluation(db_session, question_id=question.id, source="human", user_id=user, **flags)

    rows = await list_flagged_by(db_session, str(me))

    assert [q.id for q, _ in rows] == [flagged_twice.id]
    assert rows[0][1].has_incorrect_answer  # the newest flag wins


async def test_open_dispute_list_leaves_out_resolved_ones(db_session):
    question = await _question(db_session)
    kept = await create_dispute(db_session, question_id=question.id, user_id=str(uuid.uuid4()), claimed_error="x", user_source="y")
    resolved = await create_dispute(
        db_session, question_id=question.id, user_id=str(uuid.uuid4()), claimed_error="x", user_source="y"
    )
    await reject_dispute(db_session, resolved.id, resolution_notes="no")

    ids = {dispute.id for dispute, _ in await list_open_disputes(db_session)}

    assert kept.id in ids
    assert resolved.id not in ids
