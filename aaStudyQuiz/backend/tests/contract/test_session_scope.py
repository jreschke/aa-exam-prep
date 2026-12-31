"""
T023 (FR-019): short-term memory is scoped to one app run. A new session id
(as issued at each app launch) starts empty; an existing session id resumes
in-progress state. Requires a live Redis instance (REDIS_URL) - skips
cleanly without one.
"""
import os
import uuid

import pytest

from app.quiz.session_store import add_answer, create_session, get_session, save_session

pytestmark = pytest.mark.skipif(
    "REDIS_URL" not in os.environ,
    reason="requires a live Redis instance - set REDIS_URL to run this for real",
)


@pytest.mark.asyncio
async def test_new_session_after_relaunch_has_empty_state(redis_client):
    session_id = str(uuid.uuid4())
    state = await create_session(redis_client, session_id, user_id="user-1", mode="category")
    assert state["questions_served"] == []
    assert state["answers"] == []

    # A relaunch issues a brand-new session id - the old one is simply never referenced again
    new_session_id = str(uuid.uuid4())
    fetched = await get_session(redis_client, new_session_id)
    assert fetched is None  # nothing under a session id that was never created


@pytest.mark.asyncio
async def test_same_session_id_resumes_in_progress_state(redis_client):
    session_id = str(uuid.uuid4())
    state = await create_session(redis_client, session_id, user_id="user-1", mode="comprehensive")
    add_answer(state, question_id="q-1", answer_option_id="a", is_correct=True)
    await save_session(redis_client, state)

    state = await get_session(redis_client, session_id)
    assert state["questions_served"] == ["q-1"]
    assert state["answers"][0]["question_id"] == "q-1"
