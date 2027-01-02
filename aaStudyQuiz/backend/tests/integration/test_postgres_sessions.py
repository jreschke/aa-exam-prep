import os
import uuid

import pytest
from sqlalchemy import text

from app.config import settings
from app.quiz.session_store import add_answer, create_session, get_session, save_session
from app.redis_client import get_redis


@pytest.mark.skipif("DATABASE_URL" not in os.environ, reason="requires test Postgres")
@pytest.mark.parametrize("mode", ["category", "comprehensive"])
async def test_postgres_quiz_state(db_session, monkeypatch, mode):
    monkeypatch.setattr(settings, "quiz_session_store", "postgres")
    client = await get_redis(db_session)
    sid = str(uuid.uuid4())
    state = await create_session(client, sid, user_id="student", mode=mode, pass_order=["q1", "q2"])
    assert await get_session(client, sid) == state
    add_answer(state, "q1", "a", is_correct=True)
    await save_session(client, state)
    assert (await get_session(client, sid))["questions_served"] == ["q1"]
    await db_session.execute(
        text("UPDATE active_quiz_session SET expires_at=now() WHERE session_key=:key"),
        {"key": "quiz_session:" + sid},
    )
    assert await get_session(client, sid) is None
    await client.set("quiz_session:" + sid, "{}", ex=-1)
    assert await get_session(client, sid) is None
