"""
T019 (Constitution VIII): resolving a dispute as valid must write a
PipelineChange row referencing the Dispute id - a correction is never a
silent edit. Requires a live Postgres instance to exercise the full
dispute -> pipeline_change write path (backend/app/disputes/resolution.py,
implemented in T046-T047). Skipped without DATABASE_URL.
"""
import os
import uuid

import pytest
from sqlalchemy import select

from app.disputes.repository import create_dispute, get_dispute
from app.disputes.resolution import apply_pipeline_correction, reject_dispute
from app.models.orm import PipelineChange, Question, ResourceChunk, SourceResource, TaxonomyCategory

pytestmark = pytest.mark.skipif(
    "DATABASE_URL" not in os.environ,
    reason="requires a live Postgres instance and app.disputes.resolution (T046-T047)",
)


async def _make_confirmed_question(db_session) -> Question:
    category = TaxonomyCategory(name=f"Test Category {uuid.uuid4()}", version=1)
    db_session.add(category)
    await db_session.flush()

    question = Question(
        stem="Sample stem?",
        options=[{"id": "a", "text": "A", "is_correct": True}, {"id": "b", "text": "B", "is_correct": False}],
        explanation="Because.",
        citation={"source_resource_id": str(uuid.uuid4()), "locator": "p.1"},
        taxonomy_category_id=category.id,
        status="confirmed",
        generation_metadata={"model": "test", "model_version": "1", "prompt_template_id": "tpl-1"},
    )
    db_session.add(question)
    await db_session.commit()
    await db_session.refresh(question)
    return question


@pytest.mark.asyncio
async def test_resolving_dispute_creates_pipeline_change_row(db_session):
    question = await _make_confirmed_question(db_session)

    dispute = await create_dispute(
        db_session,
        question_id=question.id,
        user_id=str(uuid.uuid4()),
        claimed_error="The dosage doesn't match the cited slide.",
        user_source="Slide 12 of the Pharmacology deck states 0.5mg/kg.",
    )

    # FR-005: disputing a confirmed item immediately reverts it to 'warned'.
    await db_session.refresh(question)
    assert question.status == "warned"

    pipeline_change = await apply_pipeline_correction(
        db_session,
        dispute.id,
        changed_component="prompt",
        description="Corrected dosage guidance in the pharmacology prompt template.",
    )

    assert pipeline_change.dispute_id == dispute.id

    resolved = await get_dispute(db_session, dispute.id)
    assert resolved.status == "resolved_valid"
    assert resolved.pipeline_change_id == pipeline_change.id


@pytest.mark.asyncio
async def test_exclude_question_stops_it_being_served(db_session):
    # A validated dispute with no in-place fix (the question wasn't a
    # factual error to correct - it was grounded in non-content, e.g. an
    # agenda slide).
    from app.quiz.repository import get_question_ids_by_category

    question = await _make_confirmed_question(db_session)

    dispute = await create_dispute(
        db_session,
        question_id=question.id,
        user_id=str(uuid.uuid4()),
        claimed_error="This is based on an agenda slide, not real content.",
        user_source="The source deck's outline slide.",
    )

    await apply_pipeline_correction(
        db_session,
        dispute.id,
        changed_component="knowledge_base",
        description="Ingestion now filters administrative slides.",
        exclude_question=True,
    )

    await db_session.refresh(question)
    assert question.status == "excluded"

    pool = await get_question_ids_by_category(db_session, [question.taxonomy_category_id])
    assert str(question.id) not in pool[str(question.taxonomy_category_id)]


@pytest.mark.asyncio
async def test_remove_source_chunk_deletes_the_grounding_chunk(db_session):
    # The "admin reference" scenario: a question grounded in a non-content
    # slide (e.g. an agenda page's own resource_chunk row) - resolving with
    # remove_source_chunk=True deletes that chunk so it can't ground
    # another question later. Uses a real ResourceChunk whose
    # (source_resource_id, locator) matches the question's citation exactly.
    resource = SourceResource(name="Test Resource", resource_type="slide_deck", license_status="cleared")
    db_session.add(resource)
    await db_session.flush()

    chunk = ResourceChunk(
        source_resource_id=resource.id,
        chunk_index=0,
        locator="page 2",
        chunk_text="Learning Objectives\n- Heart\n- Coronaries\n- Valves",
        embedding=[0.0] * 1024,
    )
    db_session.add(chunk)
    await db_session.flush()

    category = TaxonomyCategory(name=f"Test Category {uuid.uuid4()}", version=1)
    db_session.add(category)
    await db_session.flush()

    question = Question(
        stem="Which structure is listed under the Cardiovascular section?",
        options=[{"id": "a", "text": "Heart", "is_correct": True}, {"id": "b", "text": "Lung", "is_correct": False}],
        explanation="Because.",
        citation={"source_resource_id": str(resource.id), "locator": "page 2"},
        taxonomy_category_id=category.id,
        status="warned",
        generation_metadata={"model": "test", "model_version": "1", "prompt_template_id": "tpl-1"},
    )
    db_session.add(question)
    await db_session.commit()
    await db_session.refresh(question)

    dispute = await create_dispute(
        db_session,
        question_id=question.id,
        user_id=str(uuid.uuid4()),
        claimed_error="This is based on an agenda page, not real content.",
        user_source="The source deck's objectives slide.",
    )

    await apply_pipeline_correction(
        db_session,
        dispute.id,
        changed_component="knowledge_base",
        description="Grounded in a Learning Objectives slide - chunk and question removed.",
        exclude_question=True,
        remove_source_chunk=True,
    )

    await db_session.refresh(question)
    assert question.status == "excluded"

    result = await db_session.execute(select(ResourceChunk).where(ResourceChunk.id == chunk.id))
    assert result.scalar_one_or_none() is None


@pytest.mark.asyncio
async def test_remove_source_chunk_is_a_noop_without_an_exact_match(db_session):
    # Older questions may carry a locator the LLM invented, so an exact
    # (source_resource_id, locator) match sometimes finds nothing - that
    # must not raise, since the question still gets excluded either way.
    question = await _make_confirmed_question(db_session)

    dispute = await create_dispute(
        db_session,
        question_id=question.id,
        user_id=str(uuid.uuid4()),
        claimed_error="This is based on an agenda page, not real content.",
        user_source="The source deck's objectives slide.",
    )

    await apply_pipeline_correction(
        db_session,
        dispute.id,
        changed_component="knowledge_base",
        description="No exact chunk match, but the question is still excluded.",
        exclude_question=True,
        remove_source_chunk=True,
    )

    await db_session.refresh(question)
    assert question.status == "excluded"


@pytest.mark.asyncio
async def test_rejecting_dispute_does_not_create_pipeline_change(db_session):
    question = await _make_confirmed_question(db_session)

    dispute = await create_dispute(
        db_session,
        question_id=question.id,
        user_id=str(uuid.uuid4()),
        claimed_error="I think this is wrong.",
        user_source="My own recollection, no cited source.",
    )

    await reject_dispute(db_session, dispute.id, resolution_notes="Claimed source does not support the correction.")

    resolved = await get_dispute(db_session, dispute.id)
    assert resolved.status == "resolved_rejected"
    assert resolved.pipeline_change_id is None

    result = await db_session.execute(select(PipelineChange).where(PipelineChange.dispute_id == dispute.id))
    assert result.scalars().first() is None
