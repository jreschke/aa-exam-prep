"""
Exercises app.evaluation.repository.create_evaluation directly against a
real DB, consistent with the rest of this test suite - see
tests/integration/test_full_flow.py's docstring for why (no shared fixture
for minting a Supabase-signed JWT, so HTTP-layer tests aren't used here).

Requires a live Postgres (DATABASE_URL) instance - skips cleanly without it.
"""
import os
import uuid

import pytest

from app.evaluation.repository import create_evaluation
from app.generation.repository import persist_candidate
from app.models.orm import TaxonomyCategory
from app.models.schemas import Citation, GenerationMetadata, QuestionCandidate, QuestionOption

pytestmark = pytest.mark.skipif(
    "DATABASE_URL" not in os.environ,
    reason="requires live Postgres (DATABASE_URL)",
)


async def _persist_a_question(db_session):
    category = TaxonomyCategory(id=uuid.uuid4(), name=f"Test Category {uuid.uuid4()}", version=1)
    db_session.add(category)
    await db_session.flush()

    candidate = QuestionCandidate(
        stem="Sample stem?",
        options=[
            QuestionOption(id="a", text="A", is_correct=True),
            QuestionOption(id="b", text="B", is_correct=False),
        ],
        explanation="Because.",
        citation=Citation(source_resource_id=str(uuid.uuid4()), locator="slide 1"),
        taxonomy_category_id=str(category.id),
        generation_metadata=GenerationMetadata(
            model="test", model_version="1", prompt_template_id="tpl-1", embedding_model="test-embed"
        ),
    )
    return await persist_candidate(db_session, candidate)


@pytest.mark.asyncio
async def test_human_rating_persists_with_user_id(db_session):
    question = await _persist_a_question(db_session)
    user_id = uuid.uuid4()

    evaluation = await create_evaluation(
        db_session,
        question_id=question.id,
        source="human",
        user_id=user_id,
        too_easy=True,
        poorly_written=True,
    )

    assert evaluation.source == "human"
    assert evaluation.user_id == user_id
    assert evaluation.model_name is None
    assert evaluation.too_easy is True
    assert evaluation.poorly_written is True
    assert evaluation.is_administrative is False
    assert evaluation.has_incorrect_answer is False


@pytest.mark.asyncio
async def test_model_evaluation_persists_with_model_name(db_session):
    question = await _persist_a_question(db_session)

    evaluation = await create_evaluation(
        db_session,
        question_id=question.id,
        source="model",
        model_name="claude-sonnet-5",
        prompt_template_id="mcq-judge-v1",
        quality_score=4,
        reasoning="Well-grounded, clear distractors.",
    )

    assert evaluation.source == "model"
    assert evaluation.model_name == "claude-sonnet-5"
    assert evaluation.prompt_template_id == "mcq-judge-v1"
    assert evaluation.user_id is None
    assert evaluation.quality_score == 4
    assert evaluation.reasoning == "Well-grounded, clear distractors."


@pytest.mark.asyncio
async def test_rating_unknown_question_raises_value_error(db_session):
    with pytest.raises(ValueError, match="no question"):
        await create_evaluation(
            db_session, question_id=uuid.uuid4(), source="human", user_id=uuid.uuid4()
        )
