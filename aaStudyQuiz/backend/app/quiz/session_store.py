"""
Short-term (session) memory store (Constitution IX / FR-012, FR-019).
Session data lives in the configured session store, keyed by a session id issued client-side at
app launch. There is NO time-based TTL by design - FR-019 says a session
ends when the user exits the app, not after N minutes idle. The client
simply stops sending that session id after exit and never reuses it, so
the old session's data becomes unreachable in practice. A generous backstop
TTL (7 days) is still set purely so Redis doesn't accumulate abandoned keys
forever - it is NOT the mechanism that defines "session end" per FR-019.
"""
import json

BACKSTOP_TTL_SECONDS = 7 * 24 * 60 * 60  # housekeeping only, not the FR-019 expiry mechanism


def _key(session_id: str) -> str:
    return f"quiz_session:{session_id}"


async def create_session(
    redis_client,
    session_id: str,
    user_id: str,
    mode: str,
    pass_order: list[str] | None = None,
    current_version: int | None = None,
    reserves: list[str] | None = None,
    question_categories: dict[str, str] | None = None,
) -> dict:
    state = {
        "session_id": session_id,
        "user_id": user_id,
        "mode": mode,
        "current_version": current_version,
        "reserves": reserves or [],
        "pass_order": pass_order or [],
        "questions_served": [],
        "answers": [],
        # question_id -> sub_category_id, used to detect a full pass through a
        # sub-category's pool within this session (T052 / FR-014). Only
        # meaningful for mode='category', which fetches a sub-category's
        # *entire* pool - comprehensive mode samples a subset, so "full pass"
        # isn't a coherent concept there.
        "question_categories": question_categories or {},
    }
    await save_session(redis_client, state)
    return state


async def get_session(redis_client, session_id: str) -> dict | None:
    raw = await redis_client.get(_key(session_id))
    if raw is None:
        return None
    return json.loads(raw)


async def save_session(redis_client, state: dict) -> None:
    await redis_client.set(_key(state["session_id"]), json.dumps(state), ex=BACKSTOP_TTL_SECONDS)


def add_answer(state: dict, question_id: str, answer_option_id: str, is_correct: bool) -> None:
    """Updates `state` in memory only. Callers save it once their database writes have succeeded."""
    state["questions_served"].append(question_id)
    state["answers"].append(
        {"question_id": question_id, "answer_option_id": answer_option_id, "is_correct": is_correct}
    )
