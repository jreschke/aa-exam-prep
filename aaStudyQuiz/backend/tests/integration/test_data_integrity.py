"""
Audit fixes that only mean something against real Postgres: license withdrawal,
excluded questions staying excluded, disputes resolving in one transaction,
correct timestamps, and a stats reset deleting everything. Requires a live
Postgres instance - skips cleanly without one.
"""
import asyncio
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.disputes.repository import create_dispute, get_dispute
from app.disputes.resolution import (
    DisputeAlreadyResolvedError,
    apply_pipeline_correction,
    reject_dispute,
)
from app.generation.retrieval import retrieve_relevant_chunks
from app.ingestion.resources import (
    activate_resource,
    create_resource,
    get_resource,
    set_license_status,
)
from app.mastery.repository import delete_for_user, get_or_create_record, record_pass_result
from app.models.orm import PipelineChange, Question, ResourceChunk, TaxonomyCategory
from app.quiz.repository import get_question_ids_by_category
from app.quiz_attempts.repository import list_recent_for_user, record_attempt

pytestmark = pytest.mark.skipif("DATABASE_URL" not in os.environ, reason="requires a live Postgres instance")


async def _category(db) -> TaxonomyCategory:
    category = TaxonomyCategory(name=f"Integrity {uuid.uuid4()}", version=1)
    db.add(category)
    await db.flush()
    return category


async def _question(db, *, status="warned", source_resource_id=None, locator="page 1") -> Question:
    category = await _category(db)
    question = Question(
        stem="Sample stem?",
        options=[{"id": "a", "text": "A", "is_correct": True}, {"id": "b", "text": "B", "is_correct": False}],
        explanation="Because.",
        citation={"source_resource_id": str(source_resource_id or uuid.uuid4()), "locator": locator},
        taxonomy_category_id=category.id,
        status=status,
        generation_metadata={"model": "test", "model_version": "1", "prompt_template_id": "tpl-1"},
    )
    db.add(question)
    await db.commit()
    return question


async def _dispute(db, question: Question):
    return await create_dispute(
        db, question_id=question.id, user_id=str(uuid.uuid4()), claimed_error="wrong", user_source="slide 1"
    )


async def _active_resource_with_chunk(db):
    resource = await create_resource(db, name=f"Deck {uuid.uuid4()}", resource_type="slide_deck")
    await set_license_status(db, resource.id, "cleared")
    await activate_resource(db, resource.id)
    db.add(
        ResourceChunk(
            source_resource_id=resource.id,
            chunk_index=0,
            locator="page 1",
            chunk_text=f"text of {resource.id}",
            embedding=[1.0] + [0.0] * 1023,
        )
    )
    await db.commit()
    return resource


async def _retrieved_ids(db, monkeypatch) -> set:
    monkeypatch.setattr("app.generation.retrieval.embed_query", lambda text: [1.0] + [0.0] * 1023)
    chunks = await retrieve_relevant_chunks(db, uuid.uuid4(), top_k=1000, query_override="anything")
    return {chunk.source_resource_id for chunk in chunks}


async def test_retrieval_only_uses_active_cleared_resources(db_session, monkeypatch):
    active = await _active_resource_with_chunk(db_session)
    assert active.id in await _retrieved_ids(db_session, monkeypatch)

    inactive = await create_resource(db_session, name=f"Deck {uuid.uuid4()}", resource_type="slide_deck")
    await set_license_status(db_session, inactive.id, "cleared")
    db_session.add(
        ResourceChunk(
            source_resource_id=inactive.id,
            chunk_index=0,
            locator="page 1",
            chunk_text="never activated",
            embedding=[1.0] + [0.0] * 1023,
        )
    )
    await db_session.commit()
    assert inactive.id not in await _retrieved_ids(db_session, monkeypatch)


async def test_withdrawing_a_license_takes_effect_everywhere(db_session, monkeypatch):
    resource = await _active_resource_with_chunk(db_session)
    question = await _question(db_session, status="confirmed", source_resource_id=resource.id)
    unrelated = await _question(db_session, status="confirmed")

    await set_license_status(db_session, resource.id, "excluded")

    assert (await get_resource(db_session, resource.id)).is_active is False
    assert resource.id not in await _retrieved_ids(db_session, monkeypatch)
    await db_session.refresh(question)
    await db_session.refresh(unrelated)
    assert question.status == "excluded"
    assert unrelated.status == "confirmed"


async def test_disputing_an_excluded_question_does_not_bring_it_back(db_session):
    question = await _question(db_session, status="excluded")
    await _dispute(db_session, question)
    await db_session.refresh(question)
    assert question.status == "excluded"
    pool = await get_question_ids_by_category(db_session, [question.taxonomy_category_id])
    assert str(question.id) not in pool[str(question.taxonomy_category_id)]


async def test_rejecting_an_accepted_dispute_keeps_the_audit_link(db_session):
    question = await _question(db_session)
    dispute = await _dispute(db_session, question)
    change = await apply_pipeline_correction(db_session, dispute.id, changed_component="prompt", description="fixed")

    with pytest.raises(DisputeAlreadyResolvedError):
        await reject_dispute(db_session, dispute.id, resolution_notes="changed my mind")
    with pytest.raises(DisputeAlreadyResolvedError):
        await apply_pipeline_correction(db_session, dispute.id, changed_component="prompt", description="again")

    resolved = await get_dispute(db_session, dispute.id)
    assert resolved.status == "resolved_valid"
    assert resolved.pipeline_change_id == change.id


async def test_failed_correction_changes_nothing(db_session):
    question = await _question(db_session, status="warned")
    question.citation = {"locator": "page 1"}  # no source_resource_id, so removing the chunk blows up
    await db_session.commit()

    dispute = await _dispute(db_session, question)
    dispute_id, question_id = dispute.id, question.id
    with pytest.raises(KeyError):
        await apply_pipeline_correction(
            db_session,
            dispute_id,
            changed_component="knowledge_base",
            description="should not stick",
            exclude_question=True,
            remove_source_chunk=True,
        )
    await db_session.rollback()

    db_session.expire_all()
    assert (await get_dispute(db_session, dispute_id)).status == "open"
    assert (await db_session.get(Question, question_id)).status == "warned"
    changes = await db_session.execute(select(PipelineChange).where(PipelineChange.dispute_id == dispute_id))
    assert changes.scalars().all() == []


async def test_correction_removes_every_chunk_sharing_the_cited_location(db_session):
    resource = await _active_resource_with_chunk(db_session)
    db_session.add(
        ResourceChunk(
            source_resource_id=resource.id,
            chunk_index=1,
            locator="page 1",
            chunk_text="same locator, second chunk",
            embedding=[1.0] + [0.0] * 1023,
        )
    )
    await db_session.commit()
    question = await _question(db_session, source_resource_id=resource.id, locator="page 1")
    dispute = await _dispute(db_session, question)

    await apply_pipeline_correction(
        db_session, dispute.id, changed_component="knowledge_base", description="agenda slide", remove_source_chunk=True
    )

    remaining = await db_session.execute(select(ResourceChunk).where(ResourceChunk.source_resource_id == resource.id))
    assert remaining.scalars().all() == []


async def test_dispute_timestamps_are_correct_in_any_database_timezone(db_session):
    question = await _question(db_session)
    dispute = await _dispute(db_session, question)
    await reject_dispute(db_session, dispute.id, resolution_notes="no")
    await db_session.refresh(dispute)

    now = datetime.now(timezone.utc)
    assert abs(now - dispute.created_at) < timedelta(minutes=1)
    assert abs(now - dispute.resolved_at) < timedelta(minutes=1)


async def test_mastery_updated_at_moves_when_a_record_changes(db_session):
    category = await _category(db_session)
    user_id = str(uuid.uuid4())
    record = await get_or_create_record(db_session, user_id=user_id, sub_category_id=category.id)
    created = record.updated_at
    await asyncio.sleep(0.01)

    record = await record_pass_result(
        db_session,
        user_id=user_id,
        sub_category_id=category.id,
        pass_was_perfect=True,
        questions_in_pass=1,
        correct_in_pass=1,
    )
    assert record.updated_at > created


async def test_resetting_stats_also_deletes_quiz_history_for_that_user_only(db_session):
    category = await _category(db_session)
    user_id, other_user_id = str(uuid.uuid4()), str(uuid.uuid4())
    await get_or_create_record(db_session, user_id=user_id, sub_category_id=category.id)
    for owner in (user_id, other_user_id):
        await record_attempt(
            db_session,
            user_id=owner,
            mode="comprehensive",
            category_ids=[],
            category_label="Comprehensive quiz",
            total_questions=1,
            correct_count=1,
        )

    await delete_for_user(db_session, user_id)

    assert await list_recent_for_user(db_session, user_id) == []
    assert len(await list_recent_for_user(db_session, other_user_id)) == 1
