"""
scripts/recategorize_top_level.py against real Postgres, with only the network
faked. Requires a live Postgres instance - skips cleanly without one.
"""
import json
import os
import uuid

import pytest

from app.models.orm import Question, TaxonomyCategory
from scripts import recategorize_top_level as recat
from tests.integration.test_relink_citations import _fake_batch_api, _succeeded

pytestmark = pytest.mark.skipif("DATABASE_URL" not in os.environ, reason="requires a live Postgres instance")


async def _setup(db):
    tag = uuid.uuid4().hex[:8]
    parent = TaxonomyCategory(name=f"Pharm {tag}", version=1)
    db.add(parent)
    await db.flush()
    first = TaxonomyCategory(name=f"Local Anesthetics {tag}", parent_id=parent.id, version=1)
    second = TaxonomyCategory(name=f"Inhalational {tag}", parent_id=parent.id, version=1)
    db.add_all([first, second])
    await db.flush()
    question = Question(
        stem="What is the MAC of sevoflurane?",
        options=[{"id": "a", "text": "2%", "is_correct": True}, {"id": "b", "text": "6%", "is_correct": False}],
        explanation="About 2%.",
        citation={"source_resource_id": str(uuid.uuid4()), "locator": "page 3"},
        taxonomy_category_id=parent.id,
        status="warned",
        generation_metadata={"model": "m"},
    )
    db.add(question)
    await db.commit()
    return question, parent, second


async def test_classify_sends_the_question_and_saves_the_choice(db_session, tmp_path):
    question, parent, target = await _setup(db_session)
    sent: list = []
    reply = json.dumps({"sub_category": target.name, "reasoning": "MAC is an inhaled-agent fact."})
    client = _fake_batch_api([_succeeded(str(question.id), reply)], sent)

    await recat.classify(db_session, client, results_path=tmp_path / "r.jsonl")

    ours = next(r for r in sent[0]["requests"] if r["custom_id"] == str(question.id))
    content = ours["params"]["messages"][0]["content"]
    assert f'filed under the broad area "{parent.name}"' in content
    assert target.name in ours["params"]["output_config"]["format"]["schema"]["properties"]["sub_category"]["enum"]
    results = [json.loads(line) for line in (tmp_path / "r.jsonl").read_text().splitlines()]
    assert results == [{"question_id": str(question.id), "sub_category": target.name}]


@pytest.mark.parametrize("reply", ["not json", json.dumps({"sub_category": "Made Up", "reasoning": "x"})])
async def test_unusable_replies_are_left_unclassified(db_session, tmp_path, reply):
    question, _, _ = await _setup(db_session)
    client = _fake_batch_api([_succeeded(str(question.id), reply)], [])

    await recat.classify(db_session, client, results_path=tmp_path / "r.jsonl")

    assert json.loads((tmp_path / "r.jsonl").read_text())["sub_category"] is None


async def test_apply_moves_only_with_write_and_records_where_it_came_from(db_session, tmp_path):
    question, parent, target = await _setup(db_session)
    results = tmp_path / "r.jsonl"
    results.write_text(json.dumps({"question_id": str(question.id), "sub_category": target.name}) + "\n")

    await recat.apply(db_session, results_path=results, write=False)
    assert question.taxonomy_category_id == parent.id

    moves = await recat.apply(db_session, results_path=results, write=True)
    await db_session.refresh(question)
    assert question.taxonomy_category_id == target.id
    assert question.generation_metadata["recategorized_from"] == str(parent.id)
    assert moves[f"{parent.name} -> {target.name}"] == 1

    assert sum((await recat.apply(db_session, results_path=results, write=True)).values()) == 0  # already moved


async def test_misfiled_list_ignores_questions_already_in_sub_categories(db_session):
    question, _, target = await _setup(db_session)
    question.taxonomy_category_id = target.id
    await db_session.commit()
    assert question.id not in {q.id for q in await recat.misfiled_questions(db_session)}
