"""
scripts/generate_batch.py must keep the questions it already paid for when one
call fails, and drop only the questions over the all/none-of-the-above cap.
"""
import uuid
from unittest.mock import AsyncMock

import pytest
from openai import OpenAIError

from app.models.schemas import Citation, GenerationMetadata, QuestionCandidate, QuestionOption
from scripts import generate_batch


def _candidate(is_all_none: bool = False) -> QuestionCandidate:
    return QuestionCandidate(
        stem="s",
        options=[QuestionOption(id=x, text=x, is_correct=x == "a") for x in "abcd"],
        explanation="e",
        citation=Citation(source_resource_id="r", locator="l"),
        taxonomy_category_id="c",
        generation_metadata=GenerationMetadata(
            model="m", model_version="m", prompt_template_id="t", embedding_model="e"
        ),
        is_all_none_of_above=is_all_none,
    )


class _Session:
    async def get(self, model, key):
        return type("Category", (), {"parent_id": "parent"})


async def _one_session():
    yield _Session()


@pytest.fixture
def persisted(monkeypatch):
    monkeypatch.setattr(generate_batch, "get_db", _one_session)
    monkeypatch.setattr(generate_batch, "used_chunk_keys", AsyncMock(return_value=set()))
    saved = AsyncMock(side_effect=lambda db, c: type("Row", (), {"id": 1, "status": "warned"}))
    monkeypatch.setattr(generate_batch, "persist_candidate", saved)
    return saved


async def test_api_failure_on_one_question_keeps_the_others(monkeypatch, persisted):
    monkeypatch.setattr(
        generate_batch,
        "generate_question_candidate",
        AsyncMock(side_effect=[_candidate(), OpenAIError("rate limited"), _candidate()]),
    )
    await generate_batch.run_batch(uuid.uuid4(), "Pharmacology", 3)
    assert persisted.await_count == 2


async def test_one_flagged_question_no_longer_rejects_the_whole_batch(monkeypatch, persisted):
    batch = [_candidate(is_all_none=True)] + [_candidate() for _ in range(18)]
    monkeypatch.setattr(generate_batch, "generate_question_candidate", AsyncMock(side_effect=batch))
    await generate_batch.run_batch(uuid.uuid4(), "Pharmacology", 19)
    assert persisted.await_count == 18


async def test_cap_setting_is_actually_used(monkeypatch, persisted):
    batch = [_candidate(is_all_none=True)] + [_candidate() for _ in range(18)]
    monkeypatch.setattr(generate_batch, "generate_question_candidate", AsyncMock(side_effect=batch))
    monkeypatch.setattr(generate_batch.settings, "all_none_of_above_max_share", 0.5)
    await generate_batch.run_batch(uuid.uuid4(), "Pharmacology", 19)
    assert persisted.await_count == 19


async def test_refuses_a_top_level_category(monkeypatch, persisted):
    class _TopLevel(_Session):
        async def get(self, model, key):
            return type("Category", (), {"parent_id": None})

    async def _top_level_session():
        yield _TopLevel()

    monkeypatch.setattr(generate_batch, "get_db", _top_level_session)
    generate = AsyncMock(return_value=_candidate())
    monkeypatch.setattr(generate_batch, "generate_question_candidate", generate)
    with pytest.raises(SystemExit, match="not a sub-category"):
        await generate_batch.run_batch(uuid.uuid4(), "Pharmacology", 1)
    generate.assert_not_awaited()
