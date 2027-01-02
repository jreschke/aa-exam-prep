"""
Sends real signed tokens through the real routes: forged tokens are rejected,
admin routes turn away everyone else, students keep their normal access, and
a quiz answer only counts once, from the session's owner.
Needs no database or Redis - requests that get through use fakes.
"""
import asyncio
import importlib.util
import time
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from jose import jwk as jose_jwk
from jose import jwt

import app.auth as auth
from app.config import settings
from app.db import get_db
from app.main import app
from app.quiz.session_store import create_session
from app.redis_client import get_redis

SECRET = "test-secret"
ADMIN_ID = str(uuid.uuid4())
STUDENT_ID = str(uuid.uuid4())
SOME_ID = uuid.uuid4()

ADMIN_ROUTES = [
    ("POST", "/resources"),
    ("PATCH", f"/resources/{SOME_ID}/license-status"),
    ("POST", f"/resources/{SOME_ID}/activate"),
    ("POST", f"/resources/{SOME_ID}/ingest-pdf"),
    ("POST", "/taxonomy"),
    ("PATCH", f"/taxonomy/{SOME_ID}"),
    ("GET", f"/disputes/{SOME_ID}"),
    ("POST", f"/disputes/{SOME_ID}/resolve"),
    ("GET", "/admin/review-coverage"),
    ("GET", "/admin/reviews"),
    ("GET", f"/admin/reviews/{SOME_ID}"),
    ("POST", f"/admin/reviews/{SOME_ID}"),
    ("POST", f"/admin/reviews/{SOME_ID}/human"),
    ("GET", "/admin/disputes"),
    ("GET", "/admin/flagged-questions"),
    ("POST", f"/admin/questions/{SOME_ID}/hide"),
    ("POST", f"/admin/questions/{SOME_ID}/restore"),
]


def _token(user_id: str, key: str = SECRET) -> dict:
    claims = {"sub": user_id, "aud": "authenticated", "exp": time.time() + 60}
    return {"Authorization": f"Bearer {jwt.encode(claims, key, algorithm='HS256')}"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "supabase_jwt_secret", SECRET)
    monkeypatch.setattr(settings, "admin_user_ids", ADMIN_ID)
    app.dependency_overrides[get_db] = lambda: AsyncMock()
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.mark.parametrize("method,path", ADMIN_ROUTES)
def test_student_is_refused_on_admin_routes(client, method, path):
    assert client.request(method, path, headers=_token(STUDENT_ID), json={}).status_code == 403


@pytest.mark.parametrize("method,path", ADMIN_ROUTES)
def test_admin_gets_past_the_check(client, method, path):
    # 422 means the request reached body validation. An empty body is enough to prove that.
    # GET has no body, so it reaches the handler, which then fails on the fake database.
    no_raise_client = TestClient(app, raise_server_exceptions=False)
    response = no_raise_client.request(method, path, headers=_token(ADMIN_ID), json={})
    assert response.status_code not in (401, 403)


def test_blank_admin_list_means_no_admins(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_user_ids", "")
    assert client.post("/taxonomy", headers=_token(ADMIN_ID), json={"name": "x"}).status_code == 403


def test_comma_separated_admin_list_allows_each_id(client, monkeypatch):
    monkeypatch.setattr(settings, "admin_user_ids", f"{uuid.uuid4()}, {ADMIN_ID}")
    response = client.post("/taxonomy", headers=_token(ADMIN_ID), json={})
    assert response.status_code == 422


def test_student_can_still_list_categories(client, monkeypatch):
    monkeypatch.setattr("app.taxonomy.routes.list_categories", AsyncMock(return_value=[]))
    assert client.get("/taxonomy", headers=_token(STUDENT_ID)).status_code == 200


def test_student_can_still_file_a_dispute(client, monkeypatch):
    dispute = {
        "id": uuid.uuid4(),
        "question_id": SOME_ID,
        "status": "open",
        "claimed_error": "wrong",
        "user_source": "slide 1",
    }
    monkeypatch.setattr(
        "app.disputes.routes.create_dispute", AsyncMock(return_value=type("Dispute", (), dispute))
    )
    monkeypatch.setattr("app.disputes.routes.attempt_auto_check", AsyncMock(return_value=None))
    body = {"question_id": str(SOME_ID), "claimed_error": "wrong", "user_source": "slide 1"}
    assert client.post("/disputes", headers=_token(STUDENT_ID), json=body).status_code == 201


@pytest.mark.parametrize("blank", ["", "   "])
def test_token_signed_with_blank_secret_is_rejected(client, monkeypatch, blank):
    monkeypatch.setattr(settings, "supabase_jwt_secret", blank)
    response = client.get("/taxonomy", headers=_token(ADMIN_ID, key=blank))
    assert response.status_code == 401


def test_token_signed_with_wrong_secret_is_rejected(client):
    assert client.get("/taxonomy", headers=_token(ADMIN_ID, key="wrong")).status_code == 401


# --- quiz answers ---


class FakeRedis:
    def __init__(self):
        self.data = {}

    async def get(self, key):
        return self.data.get(key)

    async def set(self, key, value, ex=None):
        self.data[key] = value


def _question(question_id):
    options = [{"id": "a", "text": "A", "is_correct": True}, {"id": "b", "text": "B", "is_correct": False}]
    return SimpleNamespace(
        id=question_id, version=1, stem="s", status="warned", explanation="e", citation={"locator": "p1"}, options=options
    )


@pytest.fixture
def quiz(client, monkeypatch):
    """A one-question comprehensive session owned by STUDENT_ID."""
    redis = FakeRedis()
    app.dependency_overrides[get_redis] = lambda: redis
    question_id, other_question_id = uuid.uuid4(), uuid.uuid4()
    asyncio.run(
        create_session(redis, "00000000-0000-4000-8000-000000000001", user_id=STUDENT_ID, mode="comprehensive", current_version=1, current={"id":str(question_id)}, pass_order=[str(question_id)])
    )
    monkeypatch.setattr(
        "app.quiz.service.get_question", AsyncMock(side_effect=lambda db, qid: _question(qid))
    )
    monkeypatch.setattr("app.quiz.service.score_attempt",AsyncMock())
    record_attempt = AsyncMock()
    monkeypatch.setattr("app.quiz.service.save_answer", record_attempt)

    def answer(qid=question_id, user=STUDENT_ID):
        return client.post(
            "/quiz/sessions/00000000-0000-4000-8000-000000000001/answers",
            headers=_token(user),
            json={"question_id": str(qid), "answer_option_id": "a"},
        )

    return SimpleNamespace(answer=answer, record_attempt=record_attempt, other_question_id=other_question_id)


def test_owner_can_answer_and_finish(quiz):
    response = quiz.answer()
    assert response.status_code == 200
    assert response.json()["session_complete"] is True
    assert quiz.record_attempt.await_count == 1
    assert quiz.record_attempt.await_args.args[4] == 1


def test_another_users_session_looks_like_it_does_not_exist(quiz):
    assert quiz.answer(user=str(uuid.uuid4())).status_code == 404
    quiz.record_attempt.assert_not_awaited()


def test_repeat_answer_replays_and_is_not_counted_twice(quiz):
    assert quiz.answer().status_code == 200
    assert quiz.answer().status_code == 200
    assert quiz.record_attempt.await_count == 1


def test_question_outside_the_session_is_refused(quiz):
    assert quiz.answer(qid=quiz.other_question_id).status_code == 409


def test_malformed_question_id_is_a_422_not_a_crash(quiz):
    assert quiz.answer(qid="not-a-uuid").status_code == 422


def test_retry_works_after_a_database_failure(quiz, client):
    # The answer must not be recorded if the save failed, or the retry would get a 409.
    quiz.record_attempt.side_effect = [RuntimeError("database hiccup"), None]
    failing_client = TestClient(app, raise_server_exceptions=False)
    first = failing_client.post(
        "/quiz/sessions/00000000-0000-4000-8000-000000000001/answers",
        headers=_token(STUDENT_ID),
        json={"question_id": _only_question_id(), "answer_option_id": "a"},
    )
    assert first.status_code == 500
    assert quiz.answer().status_code == 200
    assert quiz.record_attempt.await_args.args[4] == 1


def _only_question_id() -> str:
    redis = app.dependency_overrides[get_redis]()
    return asyncio.run(_read_pass_order(redis))[0]


async def _read_pass_order(redis) -> list[str]:
    from app.quiz.session_store import get_session

    return (await get_session(redis, "00000000-0000-4000-8000-000000000001"))["pass_order"]


@pytest.mark.parametrize("count", [-100, 0, 201])
def test_out_of_range_question_count_is_refused(client, count):
    body = {"mode": "comprehensive", "question_count": count}
    app.dependency_overrides[get_redis] = lambda: FakeRedis()
    assert client.post("/quiz/sessions", headers=_token(STUDENT_ID), json=body).status_code == 422


# --- disputes survive a failing lookup ---


@pytest.fixture
def dispute_body(monkeypatch):
    dispute = dict(id=uuid.uuid4(), question_id=SOME_ID, status="open", claimed_error="x", user_source="y")
    monkeypatch.setattr("app.disputes.routes.create_dispute", AsyncMock(return_value=SimpleNamespace(**dispute)))
    return {"question_id": str(SOME_ID), "claimed_error": "x", "user_source": "y"}


def test_dispute_is_still_accepted_when_the_lookup_fails(client, monkeypatch, dispute_body):
    monkeypatch.setattr("app.disputes.routes.attempt_auto_check", AsyncMock(side_effect=RuntimeError("service down")))
    response = client.post("/disputes", headers=_token(STUDENT_ID), json=dispute_body)
    assert response.status_code == 201
    assert response.json()["lead_locator"] is None


def test_dispute_is_still_accepted_when_the_lookup_hangs(client, monkeypatch, dispute_body):
    async def hang(db, dispute_id):
        await asyncio.sleep(30)

    monkeypatch.setattr("app.disputes.routes.attempt_auto_check", hang)
    monkeypatch.setattr("app.disputes.routes.AUTO_CHECK_TIMEOUT_SECONDS", 0.01)
    started = time.monotonic()
    assert client.post("/disputes", headers=_token(STUDENT_ID), json=dispute_body).status_code == 201
    assert time.monotonic() - started < 5


def test_oversized_dispute_text_is_refused(client, dispute_body):
    dispute_body["user_source"] = "x" * 5001
    assert client.post("/disputes", headers=_token(STUDENT_ID), json=dispute_body).status_code == 422


# --- signing keys ---


def _signed_with_new_key(kid: str) -> tuple[dict, dict]:
    """Returns (request headers carrying a real ES256 token, the matching public JWK)."""
    private_key = ec.generate_private_key(ec.SECP256R1())
    pem = private_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()
    public_jwk = {**jose_jwk.construct(pem, "ES256").public_key().to_dict(), "kid": kid}
    claims = {"sub": STUDENT_ID, "aud": "authenticated", "exp": time.time() + 60}
    token = jwt.encode(claims, pem, algorithm="ES256", headers={"kid": kid})
    return {"Authorization": f"Bearer {token}"}, public_jwk


@pytest.fixture
def key_cache(monkeypatch):
    """A key cache that was last filled 60 seconds ago, holding only an old key."""
    monkeypatch.setattr(auth, "_jwks_cache", {"keys": [{"kid": "old"}], "fetched_at": time.monotonic() - 60})


def test_token_from_a_freshly_rotated_key_is_accepted(client, monkeypatch, key_cache):
    headers, public_jwk = _signed_with_new_key("new")
    monkeypatch.setattr(auth, "_fetch_jwks", AsyncMock(return_value=[public_jwk]))
    monkeypatch.setattr("app.taxonomy.routes.list_categories", AsyncMock(return_value=[]))
    assert client.get("/taxonomy", headers=headers).status_code == 200


def test_made_up_key_ids_cannot_hammer_supabase(client, monkeypatch, key_cache):
    headers, _ = _signed_with_new_key("made-up")
    fetch = AsyncMock(return_value=[])
    monkeypatch.setattr(auth, "_fetch_jwks", fetch)
    assert client.get("/taxonomy", headers=headers).status_code == 401
    assert client.get("/taxonomy", headers=headers).status_code == 401
    assert fetch.await_count == 1


async def test_first_login_after_boot_fetches_keys_even_on_a_young_clock(monkeypatch):
    # A machine that booted seconds ago has a small monotonic clock. Loads a fresh copy
    # of the module so this checks the cache's real starting value.
    spec = importlib.util.spec_from_file_location("fresh_auth", auth.__file__)
    fresh_auth = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fresh_auth)
    monkeypatch.setattr(fresh_auth.time, "monotonic", lambda: 5.0)
    monkeypatch.setattr(fresh_auth, "_fetch_jwks", AsyncMock(return_value=[{"kid": "k1"}]))
    assert await fresh_auth._get_jwk_for_kid("k1") == {"kid": "k1"}


def test_token_switching_to_hs256_is_a_401_not_a_crash(client, monkeypatch, key_cache):
    _, public_jwk = _signed_with_new_key("k1")
    monkeypatch.setattr(auth, "_fetch_jwks", AsyncMock(return_value=[public_jwk]))
    claims = {"sub": ADMIN_ID, "aud": "authenticated", "exp": time.time() + 60}
    token = jwt.encode(claims, "anything", algorithm="HS256", headers={"kid": "k1"})
    assert client.get("/taxonomy", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_supabase_outage_is_a_503_not_a_crash(client, monkeypatch, key_cache):
    headers, _ = _signed_with_new_key("new")
    monkeypatch.setattr(auth, "_fetch_jwks", AsyncMock(side_effect=httpx.ConnectError("down")))
    assert client.get("/taxonomy", headers=headers).status_code == 503


def test_a_removed_setting_in_an_older_env_file_does_not_crash_startup(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("EMBEDDING_DIMENSIONS=1024\n")
    assert type(settings)(_env_file=env_file).frontend_origins



# --- who is an admin, and what an admin's flag does ---


@pytest.mark.parametrize("user,expected", [(ADMIN_ID, True), (STUDENT_ID, False)])
def test_me_tells_the_frontend_whether_to_show_admin_pages(client, user, expected):
    assert client.get("/me", headers=_token(user)).json()["is_admin"] is expected


def _rating(**flags):
    fields = dict(
        id=uuid.uuid4(), question_id=SOME_ID, source="human", is_administrative=False,
        has_incorrect_answer=False, too_easy=False, poorly_written=False, quality_score=None,
    )
    return SimpleNamespace(**{**fields, **flags})


@pytest.mark.parametrize(
    "user,flags,hides",
    [
        (ADMIN_ID, {"is_administrative": True}, True),
        (ADMIN_ID, {"has_incorrect_answer": True}, True),
        (ADMIN_ID, {"too_easy": True}, False),
        (STUDENT_ID, {"is_administrative": True}, False),
        (STUDENT_ID, {"has_incorrect_answer": True}, False),
    ],
)
def test_only_an_admins_serious_flags_hide_the_question(client, monkeypatch, user, flags, hides):
    monkeypatch.setattr("app.evaluation.routes.create_evaluation", AsyncMock(return_value=_rating(**flags)))
    hide = AsyncMock(return_value=SimpleNamespace(status="excluded"))
    monkeypatch.setattr("app.evaluation.routes.hide_question", hide)

    response = client.post(f"/questions/{SOME_ID}/ratings", headers=_token(user), json=flags)

    assert response.status_code == 201
    assert response.json()["question_hidden"] is hides
    assert hide.await_count == (1 if hides else 0)


# --- a crash still reaches the browser readably ---


def test_crash_returns_json_with_cors_headers_so_the_browser_can_read_it(client, monkeypatch):
    monkeypatch.setattr("app.taxonomy.routes.list_categories", AsyncMock(side_effect=RuntimeError("boom")))
    origin = settings.frontend_origins.split(",")[0].strip()

    response = client.get("/taxonomy", headers={**_token(STUDENT_ID), "Origin": origin})

    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    assert response.headers["access-control-allow-origin"] == origin
