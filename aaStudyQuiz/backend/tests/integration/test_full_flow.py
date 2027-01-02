"""
T061: full flow — ingest resource → generate → take category quiz →
dispute an item → resolve → verify pipeline-change logged.

Exercises the repository/service layer directly rather than through
FastAPI's HTTP layer (consistent with the rest of this test suite - see
tests/contract/test_pipeline_change_logging.py), since there's no shared
fixture here for minting a Supabase-signed JWT. The "generate" step
persists a QuestionCandidate directly via
app.generation.repository.persist_candidate rather than calling the real
LLM - the LLM call itself is already covered by
tests/unit/test_llm_client.py and tests/unit/test_generation_pipeline.py,
and a live LLM call would make this test slow, flaky, and non-free to run
on every CI invocation for no additional coverage of what T061 is actually
about (the plumbing between ingestion, quiz-serving, and disputes).

Requires a live Postgres (DATABASE_URL) and Redis (REDIS_URL) instance -
skips cleanly without both.
"""
import os
import uuid

import pytest

from app.disputes.repository import create_dispute, get_dispute
from app.disputes.resolution import apply_pipeline_correction
from app.generation.repository import persist_candidate
from app.ingestion.resources import activate_resource, create_resource, set_license_status
from app.models.orm import PipelineChange, TaxonomyCategory
from app.models.schemas import Citation, GenerationMetadata, QuestionCandidate, QuestionOption
from app.quiz.answer_evaluation import evaluate_answer
from app.quiz.repository import get_question_ids_by_category
from app.quiz.sampler_category import build_pass_order, next_unserved_question
from app.quiz.session_store import add_answer, create_session, get_session, save_session

pytestmark = pytest.mark.skipif(
    "DATABASE_URL" not in os.environ or "REDIS_URL" not in os.environ,
    reason="requires live Postgres (DATABASE_URL) and Redis (REDIS_URL)",
)


@pytest.mark.asyncio
async def test_ingest_generate_quiz_dispute_resolve_flow(db_session, redis_client, approve_revision):
    user_id = str(uuid.uuid4())

    # 1. Ingest: a resource must be license-cleared and activated before
    # anything generated from it can be treated as grounded (Constitution
    # I/VII, FR-018).
    resource = await create_resource(db_session, name=f"Test Slide Deck {uuid.uuid4()}", resource_type="slide_deck")
    await set_license_status(db_session, resource.id, "cleared")
    resource = await activate_resource(db_session, resource.id)
    assert resource.is_active

    category = TaxonomyCategory(name=f"Test Sub-Category {uuid.uuid4()}", version=1)
    db_session.add(category)
    await db_session.flush()

    # 2. Generate: persist a validated candidate as a 'warned' Question,
    # same as app.generation.pipeline does after retrieve -> draft -> validate.
    candidate = QuestionCandidate(
        stem="Which agent is most appropriate for rapid-sequence induction?",
        options=[
            QuestionOption(id="a", text="Propofol", is_correct=True),
            QuestionOption(id="b", text="Midazolam", is_correct=False),
        ],
        explanation="Propofol's rapid onset and short duration suit RSI.",
        citation=Citation(source_resource_id=str(resource.id), locator="slide 4"),
        taxonomy_category_id=str(category.id),
        generation_metadata=GenerationMetadata(
            model="test", model_version="1", prompt_template_id="tpl-1", embedding_model="test-embed"
        ),
    )
    question = await persist_candidate(db_session, candidate)
    assert question.status == "warned"

    assert not await get_question_ids_by_category(db_session, [category.id])
    await approve_revision(question)
    # Promote to confirmed so we can later observe the dispute reverting it (FR-005).
    question.status = "confirmed"
    await db_session.commit()

    # 3. Take a category quiz: single-question pool, single-pass session.
    pool = (await get_question_ids_by_category(db_session, [category.id]))[str(category.id)]
    assert pool == [str(question.id)]

    pass_order = build_pass_order(pool)
    session_id = str(uuid.uuid4())
    await create_session(
        redis_client,
        session_id,
        user_id=user_id,
        mode="category",
        pass_order=pass_order,
        question_categories={str(question.id): str(category.id)},
    )

    result = evaluate_answer(question, "b")  # answer incorrectly
    assert not result.is_correct

    state = await get_session(redis_client, session_id)
    add_answer(state, str(question.id), "b", is_correct=False)
    await save_session(redis_client, state)
    state = await get_session(redis_client, session_id)
    assert next_unserved_question(state["pass_order"], state["questions_served"]) is None  # pass complete

    # 4. Dispute the item.
    dispute = await create_dispute(
        db_session,
        question_id=question.id,
        user_id=user_id,
        claimed_error="The explanation conflates onset speed with duration.",
        user_source="Slide 4 of the same deck distinguishes the two explicitly.",
    )

    await db_session.refresh(question)
    assert question.status == "warned"  # FR-005: disputing a confirmed item reverts it

    # 5. Resolve the dispute as valid -> pipeline correction logged.
    pipeline_change = await apply_pipeline_correction(
        db_session,
        dispute.id,
        changed_component="prompt",
        description="Clarified onset-vs-duration distinction in the induction-agent prompt template.",
    )

    resolved_dispute = await get_dispute(db_session, dispute.id)
    assert resolved_dispute.status == "resolved_valid"
    assert resolved_dispute.pipeline_change_id == pipeline_change.id
    assert pipeline_change.dispute_id == dispute.id

    from sqlalchemy import select

    stored_change = (
        await db_session.execute(select(PipelineChange).where(PipelineChange.id == pipeline_change.id))
    ).scalar_one()
    assert stored_change.description.startswith("Clarified onset-vs-duration")
