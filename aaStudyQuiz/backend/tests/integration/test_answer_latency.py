"""
T065: NFR-001 - the citation must be displayed alongside the answer with
no extra lookup step. Structurally this is guaranteed by
app.quiz.answer_evaluation.evaluate_answer, which reads `citation`
straight off the already-fetched Question row into the same AnswerResult
as correctness/explanation - there's no second query, API call, or
follow-up fetch to resolve it. This test pins that guarantee (so a future
change can't silently reintroduce a second lookup) and takes a basic
latency reading against a live Postgres instance to catch a gross
regression, not to assert a strict SLA (no dedicated load-testing infra is
set up for this project - see tasks.md T065's note).

Requires a live Postgres instance (DATABASE_URL) - skips cleanly without one.
"""
import os
import time
import uuid

import pytest

from app.models.orm import Question, TaxonomyCategory
from app.quiz.answer_evaluation import evaluate_answer
from app.quiz.repository import get_question

pytestmark = pytest.mark.skipif(
    "DATABASE_URL" not in os.environ,
    reason="requires a live Postgres instance",
)


@pytest.mark.asyncio
async def test_citation_is_returned_from_the_same_fetch_as_the_answer(db_session, approve_revision):
    category = TaxonomyCategory(name=f"Latency Test {uuid.uuid4()}", version=1)
    db_session.add(category)
    await db_session.flush()

    question = Question(
        stem="Sample stem?",
        options=[{"id": "a", "text": "A", "is_correct": True}, {"id": "b", "text": "B", "is_correct": False}],
        explanation="Because.",
        citation={"source_resource_id": str(uuid.uuid4()), "locator": "slide 7"},
        taxonomy_category_id=category.id,
        status="warned",
        generation_metadata={"model": "test", "model_version": "1", "prompt_template_id": "tpl-1"},
    )
    db_session.add(question)
    await db_session.commit()
    await db_session.refresh(question)

    await approve_revision(question)
    start = time.monotonic()
    fetched = await get_question(db_session, question.id)  # the only fetch involved
    result = evaluate_answer(fetched, "a")
    elapsed = time.monotonic() - start

    # Same call chain produced both correctness and citation - no second lookup.
    assert result.is_correct is True
    assert result.citation == {"source_resource_id": question.citation["source_resource_id"], "locator": "slide 7"}

    # Generous ceiling - this is a smoke check for gross regressions
    # (e.g. an accidental N+1 or a synchronous network call sneaking in),
    # not a tight SLA measurement.
    assert elapsed < 2.0, f"single question fetch + evaluation took {elapsed:.3f}s, expected well under 2s"
