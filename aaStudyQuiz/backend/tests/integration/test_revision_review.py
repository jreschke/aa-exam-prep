import os
import uuid
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy import select, text

from app.admin.routes import review_coverage
from app.config import settings
from app.disputes.repository import create_dispute
from app.evaluation import review
from app.evaluation.fixer import FixResult
from app.evaluation.judge import JudgeResult
from app.models.orm import (
    Question,
    QuestionEvaluation,
    ResourceChunk,
    SourceResource,
    TaxonomyCategory,
)
from app.quiz.repository import get_question
from app.quiz.routes import AnswerSubmit, SessionCreate, start_session, submit_answer
from app.quiz.session_store import create_session
from scripts import run_fix, run_judge

pytestmark = pytest.mark.skipif("DATABASE_URL" not in os.environ, reason="requires Postgres")
PASSAGE = "The first letter is A."


def verdict(**changes):
    fields = dict(
        is_administrative=False,
        has_incorrect_answer=False,
        too_easy=False,
        poorly_written=False,
        quality_score=5,
        reasoning="Supported",
        source_support="supported",
        evidence=PASSAGE,
    )
    return JudgeResult(**{**fields, **changes})


@pytest.fixture
def judge(monkeypatch):
    monkeypatch.setattr(settings, "review_model", "independent")
    fake = Mock(return_value=verdict())
    monkeypatch.setattr(review, "judge_question", fake)
    return fake


async def seed(db, copies=1, status="warned"):
    topic = TaxonomyCategory(name=str(uuid.uuid4()), version=1)
    source = SourceResource(
        name="fixture", resource_type="study_guide", license_status="cleared", is_active=True
    )
    db.add_all([topic, source])
    await db.flush()
    for i in range(copies):
        db.add(
            ResourceChunk(
                source_resource_id=source.id,
                chunk_index=i,
                chunk_text=PASSAGE,
                locator="page 1",
                embedding=[0.1] * 1024,
            )
        )
    q = Question(
        stem="First letter?",
        options=[dict(id=x, text=x, is_correct=x == "A") for x in "ABCD"],
        explanation=PASSAGE,
        citation={"source_resource_id": str(source.id), "locator": "page 1"},
        taxonomy_category_id=topic.id,
        status=status,
        generation_metadata={"model": "writer"},
    )
    db.add(q)
    await db.commit()
    return q, topic


async def test_pass_is_per_revision_and_retry_safe(db_session, judge):
    db = db_session
    q, topic = await seed(db)
    assert await get_question(db, q.id) is None
    assert await review.review_one(db, q.id, 1) == "passed"
    assert await review.review_one(db, q.id, 1) == "stale"
    assert (await get_question(db, q.id)).status == "warned"
    q.explanation = "Revised"
    await db.commit()
    assert q.version == 2 and q.review_state == "pending"
    assert await review.review_one(db, q.id, 1) == "stale"
    judge.assert_called_once_with(q, PASSAGE, "independent")
    assert await get_question(db, q.id) is None
    assert (
        await db.execute(
            text(
                "SELECT snapshot->>'explanation' FROM question_revision WHERE question_id=:id ORDER BY version"
            ),
            {"id": q.id},
        )
    ).scalars().all() == [PASSAGE, "Revised"]
    assert (
        await db.scalars(
            select(QuestionEvaluation.question_version).where(QuestionEvaluation.question_id == q.id)
        )
    ).all() == [1]
    row = next(r for r in await review_coverage(db, "admin") if r["topic"] == topic.name)
    assert row["pending"] == 1 and row["available"] == 0
    assert len(await run_judge.batch(db, 1)) == 1


@pytest.mark.parametrize("copies", [0, 2])
async def test_missing_or_ambiguous_source_never_calls_model(db_session, judge, copies):
    q, _ = await seed(db_session, copies)
    assert await review.review_one(db_session, q.id, 1) == "held"
    judge.assert_not_called()


async def test_timeout_never_passes_or_consumes_revision(db_session, judge):
    q, _ = await seed(db_session)
    judge.side_effect = TimeoutError()
    with pytest.raises(TimeoutError):
        await review.review_one(db_session, q.id, 1)
    assert await get_question(db_session, q.id) is None
    judge.side_effect = None
    judge.return_value = verdict(evidence="fabricated quote")
    assert await review.review_one(db_session, q.id, 1) == "held"


async def test_pass_cannot_release_exclusion_or_open_dispute(db_session, judge):
    q, _ = await seed(db_session, status="excluded")
    assert await review.review_one(db_session, q.id, 1) == "passed"
    assert await get_question(db_session, q.id) is None
    q, _ = await seed(db_session)
    await create_dispute(
        db_session, question_id=q.id, user_id=str(uuid.uuid4()), claimed_error="x", user_source="y"
    )
    assert await review.review_one(db_session, q.id, 1) == "passed"
    assert await get_question(db_session, q.id) is None


async def test_repair_waits_for_second_review(db_session, judge, monkeypatch):
    q, _ = await seed(db_session)
    judge.return_value = verdict(source_support="contradicted")
    assert await review.review_one(db_session, q.id, 1) == "held"
    fix = AsyncMock(return_value=FixResult("Repaired", q.options, PASSAGE, False, "writer", "test"))
    monkeypatch.setattr(run_fix, "fix_question", fix)
    assert await run_fix.run_fixes(db_session, 1, [q.id]) == (1, 1)
    assert await run_fix.run_fixes(db_session, 1, [q.id]) == (0, 0)
    assert await get_question(db_session, q.id) is None
    judge.return_value = verdict()
    assert await review.review_one(db_session, q.id, 2) == "passed"
    assert (await get_question(db_session, q.id)).stem == "Repaired"


@pytest.mark.skipif("REDIS_URL" not in os.environ, reason="requires Redis")
@pytest.mark.parametrize("mode", ["category", "comprehensive"])
async def test_changed_question_is_never_scored(db_session, redis_client, judge, monkeypatch, mode):
    db = db_session
    user = str(uuid.uuid4())
    q, topic = await seed(db)
    await review.review_one(db, q.id, 1)
    if mode == "category":
        session = await start_session(
            SessionCreate(mode=mode, category_ids=[topic.id]), db, redis_client, user
        )
        sid = session.session_id
    else:
        reserve, _ = await seed(db)
        await review.review_one(db, reserve.id, 1)
        sid = str(uuid.uuid4())
        await create_session(
            redis_client,
            sid,
            user,
            mode,
            pass_order=[str(q.id)],
            current_version=1,
            current={"id": str(q.id)},
            reserves=[str(reserve.id)],
        )
    q.stem = "Revised"
    await db.commit()
    await review.review_one(db, q.id, 2)
    attempts, mastery = AsyncMock(), AsyncMock()
    monkeypatch.setattr("app.quiz.service.save_answer", attempts)
    monkeypatch.setattr("app.quiz.service.score_attempt", mastery)
    result = await submit_answer(
        sid, AnswerSubmit(question_id=q.id, answer_option_id="A"), db, redis_client, user
    )
    assert result.skipped and result.is_correct is None
    if mode == "category":
        assert result.session_complete and result.total_questions == 0
    else:
        assert result.next_question.id == str(reserve.id) and result.total_questions == 1
    attempts.assert_not_awaited()
    mastery.assert_not_awaited()


async def test_replacing_source_invalidates_earlier_pass(db_session, judge):
    q, _ = await seed(db_session)
    assert await review.review_one(db_session, q.id, 1) == "passed"
    await db_session.execute(
        text("UPDATE resource_chunk SET chunk_text='changed' WHERE source_resource_id=:id"),
        {"id": uuid.UUID(q.citation["source_resource_id"])},
    )
    await db_session.commit()
    await db_session.refresh(q)
    assert q.version == 2 and q.review_state == "pending"
    assert await get_question(db_session, q.id) is None


@pytest.mark.parametrize("mode", ["category", "comprehensive"])
async def test_postgres_quiz_starts_and_grades_current_version(db_session, judge, monkeypatch, mode):
    from app.quiz.session_store import get_session
    from app.redis_client import PostgresSessions

    db = db_session
    store = PostgresSessions(db)
    user = str(uuid.uuid4())
    q, topic = await seed(db)
    parent = TaxonomyCategory(name=str(uuid.uuid4()), version=1)
    db.add(parent)
    await db.flush()
    topic.parent_id = parent.id
    await db.commit()
    await review.review_one(db, q.id, 1)
    monkeypatch.setattr("app.quiz.routes.list_categories", AsyncMock(return_value=[topic]))
    session = await start_session(
        SessionCreate(mode=mode, category_ids=[topic.id], question_count=1), db, store, user
    )
    assert session.first_question.id == str(q.id)
    assert all("is_correct" not in opt for opt in session.first_question.options)
    answer = await submit_answer(
        session.session_id, AnswerSubmit(question_id=q.id, answer_option_id="A"), db, store, user
    )
    assert answer.session_complete and answer.is_correct and answer.total_questions == 1
    assert (await get_session(store, session.session_id))["answers"][0]["version"] == 1


async def test_center_evidence_access_and_recheck(db_session, judge):
    from fastapi import HTTPException

    from app.admin.reviews import Action, detail, queue, request_action
    from scripts.review_queue import claim, process

    db = db_session
    admin = str(uuid.uuid4())
    q, topic = await seed(db)
    judge.return_value = verdict(evidence="No exact match")
    assert await review.review_one(db, q.id, 1) == "held"
    rows = await queue("held", topic.id, "First", 0, db, admin)
    assert rows["total"] == 1 and rows["items"][0]["id"] == q.id
    data = await detail(q.id, None, db, admin)
    assert data["passage"] is None and "excerpt" not in data["review"]
    await db.execute(
        text("INSERT INTO presentation_access(user_id,approved,changed_by) VALUES (:id,true,:id)"),
        {"id": uuid.UUID(admin)},
    )
    await db.commit()
    data = await detail(q.id, 1, db, admin)
    assert data["passage"] == PASSAGE and data["review"]["excerpt"] == "No exact match"
    assert data["review"]["matched"] is False
    action = Action(action="verify", version=1)
    assert (await request_action(q.id, action, db, admin))["state"] == "queued"
    with pytest.raises(HTTPException) as error:
        await request_action(q.id, action, db, admin)
    assert error.value.status_code == 409
    judge.return_value = verdict()
    job = await claim(db)
    assert await process(db, job) == "passed"
    assert await claim(db) is None
    d = await detail(q.id, None, db, admin)
    assert d["version"] == 2 and d["requests"][0]["state"] == "passed"
    assert [r["decision"] for r in d["versions"]] == ["passed", "held"]
    assert (await detail(q.id, 1, db, admin))["actions"] == []
    with pytest.raises(HTTPException):
        await request_action(q.id, action, db, admin)


async def test_center_move_and_stale_request(db_session, judge):
    from app.admin.reviews import Action, detail, request_action
    from scripts.review_queue import claim, process

    db = db_session
    admin = str(uuid.uuid4())
    q, topic = await seed(db)
    other = TaxonomyCategory(name=str(uuid.uuid4()), version=1, parent_id=topic.id)
    db.add(other)
    await db.commit()
    action = Action(action="categorize", version=1, topic_id=other.id)
    assert (await request_action(q.id, action, db, admin))["version"] == 2
    assert q.review_state == "pending" and q.taxonomy_category_id == other.id
    await request_action(q.id, Action(action="verify", version=2), db, admin)
    job = await claim(db)
    q.status = "excluded"
    await db.commit()
    assert await process(db, job) == "stale"
    assert not (await detail(q.id, None, db, admin))["actions"]
    judge.assert_not_called()


async def test_center_correction_requires_new_verdict(db_session, judge, monkeypatch):
    from app.admin.reviews import Action, detail, request_action
    from scripts.review_queue import claim, process

    db = db_session
    admin = str(uuid.uuid4())
    q, _ = await seed(db)
    judge.return_value = verdict(has_incorrect_answer=True)
    assert await review.review_one(db, q.id, 1) == "held"
    assert (await detail(q.id, None, db, admin))["actions"] == ["correct"]
    fix = FixResult("Edited stem", q.options, PASSAGE, False, "other-writer", "fix-template")
    monkeypatch.setattr("scripts.review_queue.fix_question", AsyncMock(return_value=fix))
    await request_action(q.id, Action(action="correct", version=1), db, admin)
    judge.return_value = verdict()
    assert await process(db, await claim(db)) == "passed"
    assert q.version == 2 and q.stem == "Edited stem"
    assert (await detail(q.id, 1, db, admin))["versions"][1]["invalid_reason"]


async def test_admin_verification_overrides_model_and_archives(db_session, judge):
    from fastapi import HTTPException

    from app.admin.repository import restore_question
    from app.admin.reviews import HumanAction, detail, human_action, queue

    db = db_session
    admin = str(uuid.uuid4())
    q, topic = await seed(db)
    judge.return_value = verdict(too_easy=True)
    assert await review.review_one(db, q.id, 1) == "held"
    await human_action(q.id, HumanAction(version=1, action="flag", reason="Course only"), db, admin)
    assert (await queue("flagged", topic.id, "", 0, db, admin))["total"] == 1
    body = HumanAction(
        version=1,
        action="human",
        reason="Checked slide",
        stem="Pick B",
        choices=list("ABCD"),
        correct=1,
        explanation="Second",
        source_text="Reviewed source",
        invalidate=True,
    )
    with pytest.raises(HTTPException) as err:
        await human_action(q.id, body, db, admin)
    assert err.value.status_code == 403
    await db.execute(
        text("INSERT INTO presentation_access(user_id,approved,changed_by) VALUES (:uid,true,:uid)"),
        {"uid": uuid.UUID(admin)},
    )
    await human_action(q.id, body, db, admin)
    assert q.review_state == "human" and q.version == 2 and q.status == "confirmed"
    assert await get_question(db, q.id)
    assert (await queue("flagged", topic.id, "", 0, db, admin))["total"] == 0
    assert await review.review_one(db, q.id, 2) == "stale"
    info = await detail(q.id, None, db, admin)
    assert info["notes"][0]["source_text"] == "Reviewed source" and not info["actions"]
    assert info["versions"][1]["invalid_reason"] == "Invalidated during human review"
    assert info["options"][1]["is_correct"] and info["passage"] == PASSAGE
    assert (await detail(q.id, None, db, str(uuid.uuid4())))["notes"][0]["source_text"] is None
    with pytest.raises(HTTPException):
        await human_action(q.id, body, db, admin)
    await human_action(q.id, HumanAction(version=2, action="deleted", reason="Duplicate"), db, admin)
    await restore_question(db, q.id)
    assert q.review_state == "deleted" and not await get_question(db, q.id)
    assert (await detail(q.id, 3, db, admin))["notes"][0]["reason"] == "Duplicate"


async def test_human_supersedes_queued_request_and_preserves_holds(db_session):
    from fastapi import HTTPException

    from app.admin.reviews import Action, HumanAction, human_action, queue, request_action

    db = db_session
    admin = str(uuid.uuid4())
    q, topic = await seed(db)
    await request_action(q.id, Action(version=1, action="verify"), db, admin)
    q.status = "excluded"
    q.generation_metadata = {"citation_hold": {"previous_status": "warned"}}
    await db.commit()
    await db.execute(text("INSERT INTO exam_screen VALUES(:qid,1,'replace',ARRAY['Course'])"), {"qid": q.id})
    assert (await queue("replace", topic.id, "", 0, db, admin))["total"] == 1
    assert (await queue("replace", topic.id, "", 0, db, admin, True))["total"] == 0
    body = HumanAction(
        version=1,
        action="human",
        reason="Revised",
        stem="First?",
        choices=list("ABCD"),
        correct=0,
        explanation="First",
    )
    await human_action(q.id, body, db, admin)
    assert q.review_state == "human" and q.status == "excluded"
    assert (await queue("replace", topic.id, "", 0, db, admin))["total"] == 0
    assert (
        await db.scalar(text("SELECT state FROM review_request WHERE question_id=:qid"), {"qid": q.id})
        == "stale"
    )
    with pytest.raises(HTTPException):
        await request_action(q.id, Action(version=2, action="verify"), db, admin)


async def test_replacement_is_private_until_explicit_approval(db_session, judge):
    from fastapi import HTTPException

    from app.admin.reviews import HumanAction, detail, human_action, queue

    db = db_session
    admin = str(uuid.uuid4())
    q, topic = await seed(db)
    await review.review_one(db, q.id, 1)
    sid = uuid.UUID(q.citation["source_resource_id"])
    src = await db.get(SourceResource, sid)
    filehash = "a" * 64
    db.add(
        ResourceChunk(
            source_resource_id=sid,
            chunk_index=1,
            chunk_text="Evidence",
            locator="page 2",
            embedding=[0.1] * 1024,
        )
    )
    await db.flush()
    params = dict(
        sid=sid,
        h=filehash,
        v=src.ingestion_version,
        p=review.digest("Evidence"),
        qid=q.id,
        uid=uuid.UUID(admin),
    )
    await db.execute(
        text("""INSERT INTO presentation_file(source_id,version,sha256,title,pages,passages)
        VALUES(:sid,:v,:h,'Title',2,jsonb_build_object('page 2',cast(:p as text)))"""),
        params,
    )
    did = await db.scalar(
        text(
            """INSERT INTO replacement_draft(question_id,version,stem,choices,correct,explanation,source_id,locator,file_hash,passage_hash)
        VALUES(:qid,1,'Draft',ARRAY['A','B','C','D'],1,'Why',:sid,'page 2',:h,:p) RETURNING id"""
        ),
        params,
    )
    await db.commit()
    assert (await get_question(db, q.id)).stem == "First letter?"
    assert (await queue("drafts", topic.id, "Draft", 0, db, admin))["total"] == 1
    body = HumanAction(
        version=1,
        action="human",
        draft_id=did,
        stem="Edited",
        choices=list("ABCD"),
        correct=1,
        explanation="Why",
        reason="Reviewed",
    )
    assert (await detail(q.id, None, db, admin))["draft"]["passage"] is None
    with pytest.raises(HTTPException):
        await human_action(q.id, body, db, admin)
    await db.execute(
        text("INSERT INTO presentation_access(user_id,approved,changed_by) VALUES(:uid,true,:uid)"), params
    )
    draft = (await detail(q.id, None, db, admin))["draft"]
    assert draft["ready"] and draft["citation"]["page"] == 2 and draft["passage"] == "Evidence"
    await db.execute(text("UPDATE presentation_file SET sha256=repeat('b',64) WHERE source_id=:sid"), params)
    with pytest.raises(HTTPException):
        await human_action(q.id, body, db, admin)
    await db.execute(text("UPDATE presentation_file SET sha256=:h WHERE source_id=:sid"), params)
    await human_action(q.id, body, db, admin)
    assert q.version == 2 and q.stem == "Edited" and q.citation["locator"] == "page 2"
    assert (await queue("drafts", topic.id, "", 0, db, admin))["total"] == 0
    assert (await detail(q.id, 1, db, admin))["stem"] == "First letter?"
