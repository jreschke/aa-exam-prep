"""
Exercises app.quiz_attempts.repository against a real DB, same pattern as
tests/integration/test_evaluation_repository.py (no shared fixture for a
Supabase-signed JWT, so HTTP-layer tests aren't used here).

Requires a live Postgres (DATABASE_URL) instance - skips cleanly without it.
"""
import os
import uuid

import pytest

from app.quiz_attempts.repository import list_recent_for_user, record_attempt

pytestmark = pytest.mark.skipif(
    "DATABASE_URL" not in os.environ,
    reason="requires live Postgres (DATABASE_URL)",
)


@pytest.mark.asyncio
async def test_category_attempt_round_trips(db_session):
    user_id = str(uuid.uuid4())
    category_id = uuid.uuid4()

    attempt = await record_attempt(
        db_session,
        user_id=user_id,
        mode="category",
        category_ids=[category_id],
        category_label="Airway Management",
        total_questions=10,
        correct_count=9,
    )

    assert attempt.mode == "category"
    assert attempt.category_ids == [category_id]
    assert attempt.category_label == "Airway Management"
    assert attempt.total_questions == 10
    assert attempt.correct_count == 9


@pytest.mark.asyncio
async def test_comprehensive_attempt_has_no_category_ids(db_session):
    user_id = str(uuid.uuid4())

    attempt = await record_attempt(
        db_session,
        user_id=user_id,
        mode="comprehensive",
        category_ids=[],
        category_label="Comprehensive quiz",
        total_questions=20,
        correct_count=15,
    )

    assert attempt.mode == "comprehensive"
    assert attempt.category_ids == []
    assert attempt.category_label == "Comprehensive quiz"


@pytest.mark.asyncio
async def test_list_recent_for_user_is_newest_first_and_respects_limit(db_session):
    user_id = str(uuid.uuid4())
    for i in range(3):
        await record_attempt(
            db_session,
            user_id=user_id,
            mode="comprehensive",
            category_ids=[],
            category_label=f"Attempt {i}",
            total_questions=5,
            correct_count=i,
        )

    attempts = await list_recent_for_user(db_session, user_id, limit=2)

    assert len(attempts) == 2
    assert attempts[0].completed_at >= attempts[1].completed_at
    assert attempts[0].category_label == "Attempt 2"
