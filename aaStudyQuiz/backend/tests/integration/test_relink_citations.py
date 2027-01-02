"""
scripts/relink_citations.py against real Postgres, and through the real Anthropic
SDK with only the network faked, so the batch request and results parsing are
exercised for real. Requires a live Postgres instance - skips cleanly without one.
"""
import json
import os
import uuid

import httpx2
import numpy as np
import pytest
from anthropic import Anthropic

from app.models.orm import Question, ResourceChunk, SourceResource, TaxonomyCategory
from scripts import relink_citations as relink

pytestmark = pytest.mark.skipif("DATABASE_URL" not in os.environ, reason="requires a live Postgres instance")

TOPICS = ["propofol dose", "airway anatomy", "renal clearance", "spinal block"]


def _vector(topic_index: int) -> list[float]:
    vector = [0.0] * 1024
    vector[topic_index] = 1.0
    return vector


def _fake_embed_query(text: str) -> list[float]:
    return _vector(next((i for i, topic in enumerate(TOPICS) if topic in text), 3))


async def _setup(db, *, status="warned", metadata=None):
    resource = SourceResource(name=f"Deck {uuid.uuid4()}", resource_type="slide_deck", license_status="cleared")
    category = TaxonomyCategory(name=f"Relink {uuid.uuid4()}", version=1)
    db.add_all([resource, category])
    await db.flush()
    for i, topic in enumerate(TOPICS):
        db.add(
            ResourceChunk(
                source_resource_id=resource.id,
                chunk_index=i,
                locator=f"page {i + 1}",
                chunk_text=f"About {topic}.",
                embedding=_vector(i),
            )
        )
    question = Question(
        stem="What is the propofol dose?",
        options=[{"id": "a", "text": "2 mg/kg", "is_correct": True}, {"id": "b", "text": "20 mg/kg", "is_correct": False}],
        explanation="Per the slide.",
        citation={"source_resource_id": str(resource.id), "locator": "Slide 99: invented", "primekg_node_ids": []},
        taxonomy_category_id=category.id,
        status=status,
        generation_metadata=metadata or {"model": "m", "model_version": "m", "prompt_template_id": "t"},
    )
    db.add(question)
    await db.commit()
    return question


@pytest.fixture
def paths(tmp_path):
    return {
        "plan_path": tmp_path / "plan.jsonl",
        "results_path": tmp_path / "results.jsonl",
    }


@pytest.fixture(autouse=True)
def fake_embeddings(monkeypatch):
    monkeypatch.setattr(relink, "embed_query", _fake_embed_query)
    monkeypatch.setattr(relink, "check_embedding_model", _no_check)


async def _no_check(db, sample=5):
    pass


def _plan_item(paths, question) -> dict:
    return next(i for i in relink._read_jsonl(paths["plan_path"]) if i["question_id"] == str(question.id))


def _write_results(paths, question, verdict, passage=0):
    # Results for this question only: other tests' rows in the shared database are out of scope.
    paths["results_path"].write_text(
        json.dumps({"question_id": str(question.id), "verdict": verdict, "passage": passage, "reasoning": "r"}) + "\n"
    )


async def _apply(db, paths, tmp_path, write):
    return await relink.apply(db, **paths, review_path=tmp_path / "review.csv", write=write)


async def test_plan_finds_the_right_page_in_the_right_document_and_changes_nothing(db_session, paths):
    question = await _setup(db_session)
    await relink.plan(db_session, plan_path=paths["plan_path"])

    item = _plan_item(paths, question)
    assert item["candidates"][0]["locator"] == "page 1"
    assert len(item["candidates"]) == relink.CANDIDATES_PER_QUESTION
    assert item["old_locator"] == "Slide 99: invented"

    await db_session.refresh(question)
    assert question.citation["locator"] == "Slide 99: invented"


async def test_plan_leaves_out_questions_excluded_for_other_reasons(db_session, paths):
    excluded = await _setup(db_session, status="excluded")
    await relink.plan(db_session, plan_path=paths["plan_path"])
    ids = {i["question_id"] for i in relink._read_jsonl(paths["plan_path"])}
    assert str(excluded.id) not in ids


async def test_plan_includes_questions_this_script_held_back(db_session, paths):
    metadata = {"model": "m", relink.HOLD_KEY: {"previous_status": "warned", "reason": "manual"}}
    held = await _setup(db_session, status="excluded", metadata=metadata)
    await relink.plan(db_session, plan_path=paths["plan_path"])
    assert _plan_item(paths, held)["candidates"]


async def test_dry_run_changes_nothing(db_session, paths, tmp_path):
    question = await _setup(db_session)
    await relink.plan(db_session, plan_path=paths["plan_path"])
    _write_results(paths, question, "contradicted")

    counts = await _apply(db_session, paths, tmp_path, write=False)

    assert counts["contradicted: held back for review"] == 1
    # Checked before any reload, so a change still waiting in memory would show up too.
    assert question.status == "warned"
    assert relink.HOLD_KEY not in question.generation_metadata


async def test_dry_run_does_not_touch_a_supported_question_either(db_session, paths, tmp_path):
    question = await _setup(db_session)
    await relink.plan(db_session, plan_path=paths["plan_path"])
    _write_results(paths, question, "supported", passage=1)

    counts = await _apply(db_session, paths, tmp_path, write=False)

    assert counts["supported: citation corrected"] == 1
    assert question.citation["locator"] == "Slide 99: invented"
    assert "citation_verified" not in question.generation_metadata


async def test_supported_corrects_the_citation_to_the_passage_claude_chose(db_session, paths, tmp_path):
    question = await _setup(db_session)
    await relink.plan(db_session, plan_path=paths["plan_path"])
    chosen = _plan_item(paths, question)["candidates"][1]["locator"]
    _write_results(paths, question, "supported", passage=2)

    await _apply(db_session, paths, tmp_path, write=True)

    await db_session.refresh(question)
    assert question.citation["locator"] == chosen
    assert question.citation["source_resource_id"]
    assert question.status == "warned"
    assert question.generation_metadata["citation_verified"]["previous_locator"] == "Slide 99: invented"


@pytest.mark.parametrize("verdict", ["contradicted", "not_found"])
async def test_unsupported_is_held_back_and_recorded_for_review(db_session, paths, tmp_path, verdict):
    question = await _setup(db_session, status="confirmed")
    await relink.plan(db_session, plan_path=paths["plan_path"])
    _write_results(paths, question, verdict)

    await _apply(db_session, paths, tmp_path, write=True)

    await db_session.refresh(question)
    assert question.status == "excluded"
    assert question.citation["locator"] == "Slide 99: invented"
    assert question.generation_metadata[relink.HOLD_KEY] == {"previous_status": "confirmed", "reason": verdict}
    assert str(question.id) in (tmp_path / "review.csv").read_text()


async def test_unverified_is_left_exactly_as_it_was(db_session, paths, tmp_path):
    question = await _setup(db_session)
    await relink.plan(db_session, plan_path=paths["plan_path"])
    _write_results(paths, question, "unverified")

    await _apply(db_session, paths, tmp_path, write=True)

    await db_session.refresh(question)
    assert question.status == "warned"
    assert question.citation["locator"] == "Slide 99: invented"


async def test_relinked_question_requires_fresh_review_before_release(db_session, paths, tmp_path):
    metadata = {"model": "m", relink.HOLD_KEY: {"previous_status": "confirmed", "reason": "manual"}}
    question = await _setup(db_session, status="excluded", metadata=metadata)
    await relink.plan(db_session, plan_path=paths["plan_path"])
    _write_results(paths, question, "supported", passage=1)

    await _apply(db_session, paths, tmp_path, write=True)

    await db_session.refresh(question)
    assert question.status == "warned"
    assert question.review_state == "pending"
    assert relink.HOLD_KEY not in question.generation_metadata


async def test_second_hold_keeps_the_original_previous_status(db_session, paths, tmp_path):
    question = await _setup(db_session, status="confirmed")
    await relink.plan(db_session, plan_path=paths["plan_path"])
    _write_results(paths, question, "not_found")
    await _apply(db_session, paths, tmp_path, write=True)

    await relink.plan(db_session, plan_path=paths["plan_path"])
    await _apply(db_session, paths, tmp_path, write=True)

    await db_session.refresh(question)
    assert question.generation_metadata[relink.HOLD_KEY]["previous_status"] == "confirmed"


async def test_question_edited_after_the_plan_is_skipped(db_session, paths, tmp_path):
    question = await _setup(db_session)
    await relink.plan(db_session, plan_path=paths["plan_path"])
    _write_results(paths, question, "contradicted")
    question.version += 1
    await db_session.commit()

    counts = await _apply(db_session, paths, tmp_path, write=True)

    assert counts["skipped: changed since the plan was made"] == 1
    await db_session.refresh(question)
    assert question.status == "warned"


def _message(text, stop_reason="end_turn"):
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": relink.VERIFY_MODEL,
        "content": [{"type": "text", "text": text}] if text else [],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 100, "output_tokens": 50},
    }


def _succeeded(question_id, text, stop_reason="end_turn"):
    return {"custom_id": question_id, "result": {"type": "succeeded", "message": _message(text, stop_reason)}}


def _fake_batch_api(result_lines, sent):
    batch = {
        "id": "batch_1",
        "type": "message_batch",
        "processing_status": "ended",
        "request_counts": {"processing": 0, "succeeded": 1, "errored": 0, "canceled": 0, "expired": 0},
        "created_at": "2026-01-01T00:00:00Z",
        "expires_at": "2026-01-02T00:00:00Z",
        "ended_at": "2026-01-01T00:10:00Z",
        "archived_at": None,
        "cancel_initiated_at": None,
        "results_url": "https://api.anthropic.com/v1/messages/batches/batch_1/results",
    }

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path.endswith("/results"):
            return httpx2.Response(200, text="\n".join(json.dumps(line) for line in result_lines))
        if request.method == "POST":
            sent.append(json.loads(request.content))
        return httpx2.Response(200, json=batch)

    return Anthropic(api_key="test", http_client=httpx2.Client(transport=httpx2.MockTransport(handler)))


async def test_verify_sends_the_right_request_and_reads_every_kind_of_result(db_session, paths):
    questions = [await _setup(db_session) for _ in range(5)]
    await relink.plan(db_session, plan_path=paths["plan_path"])
    # Narrow the plan to this test's questions: the database is shared with other tests.
    ids = [str(q.id) for q in questions]
    items = [i for i in relink._read_jsonl(paths["plan_path"]) if i["question_id"] in ids]
    paths["plan_path"].write_text("".join(json.dumps(i) + "\n" for i in items))

    verdict = json.dumps({"verdict": "supported", "supporting_passage": 2, "reasoning": "It says so."})
    bad_passage = json.dumps({"verdict": "supported", "supporting_passage": 9, "reasoning": "?"})
    sent: list = []
    client = _fake_batch_api(
        [
            _succeeded(ids[0], verdict),
            _succeeded(ids[1], verdict, stop_reason="refusal"),  # readable text must not count
            _succeeded(ids[2], "not json"),
            _succeeded(ids[3], bad_passage),
            {"custom_id": ids[4], "result": {"type": "expired"}},
        ],
        sent,
    )

    relink.verify(client, **paths)

    request = sent[0]["requests"][0]
    assert request["params"]["model"] == relink.VERIFY_MODEL
    assert request["params"]["output_config"]["format"]["schema"]["properties"]["verdict"]
    assert "temperature" not in request["params"]
    assert "About propofol dose." in request["params"]["messages"][0]["content"]
    assert len(sent[0]["requests"]) == 5

    results = {r["question_id"]: r for r in relink._read_jsonl(paths["results_path"])}
    assert (results[ids[0]]["verdict"], results[ids[0]]["passage"]) == ("supported", 2)
    for question_id in ids[1:]:
        assert results[question_id]["verdict"] == "unverified"


async def test_verify_limit_sends_only_a_sample(db_session, paths):
    await _setup(db_session)
    await _setup(db_session)
    await relink.plan(db_session, plan_path=paths["plan_path"])
    sent: list = []
    relink.verify(_fake_batch_api([], sent), **paths, limit=1)
    assert len(sent[0]["requests"]) == 1


class _FakeRows:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class _FakeDB:
    def __init__(self, rows):
        self.rows = rows

    async def execute(self, stmt):
        return _FakeRows(self.rows)


async def test_model_check_passes_when_chunks_re_embed_the_same(monkeypatch):
    monkeypatch.undo()
    monkeypatch.setattr(relink, "embed_passages", lambda texts: [[1.0, 0.0]])
    await relink.check_embedding_model(_FakeDB([("text", np.array([1.0, 0.0]))]))


async def test_model_check_stops_the_run_on_the_wrong_model(monkeypatch):
    monkeypatch.undo()
    monkeypatch.setattr(relink, "embed_passages", lambda texts: [[0.0, 1.0]])
    with pytest.raises(SystemExit, match="mismatch"):
        await relink.check_embedding_model(_FakeDB([("text", np.array([1.0, 0.0]))]))


async def test_model_check_stops_on_an_empty_database(monkeypatch):
    monkeypatch.undo()
    with pytest.raises(SystemExit, match="no chunks"):
        await relink.check_embedding_model(_FakeDB([]))
