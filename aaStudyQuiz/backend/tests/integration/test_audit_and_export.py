"""
T066: verify NFR-002 (dispute audit trail is inspectable after the fact -
who disputed what, what evidence was given, what changed) and NFR-003
(a user can export/delete their own long-term mastery stats) end-to-end.

NFR-002 previously had no read path at all - app.disputes.repository could
only be written to, never queried back for a single dispute's full detail.
This test exercises the GET /disputes/{id} route added alongside it
(app.disputes.routes.get_dispute_detail) at the service-function level
(repository/resolution/routes' business logic), same pattern as the rest
of this suite. Requires a live Postgres instance - skips without one.
"""
import os
import uuid

import pytest

from app.disputes.repository import create_dispute
from app.disputes.resolution import apply_pipeline_correction
from app.disputes.routes import get_dispute_detail
from app.mastery.repository import delete_for_user, get_or_create_record, list_for_user
from app.models.orm import Question, TaxonomyCategory

pytestmark = pytest.mark.skipif(
    "DATABASE_URL" not in os.environ,
    reason="requires a live Postgres instance",
)


@pytest.mark.asyncio
async def test_dispute_audit_trail_is_fully_inspectable_after_resolution(db_session):
    """NFR-002: who disputed what, what evidence they gave, what changed - all readable back."""
    category = TaxonomyCategory(name=f"Audit Test {uuid.uuid4()}", version=1)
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

    disputing_user = str(uuid.uuid4())
    dispute = await create_dispute(
        db_session,
        question_id=question.id,
        user_id=disputing_user,
        claimed_error="The dosage doesn't match the cited slide.",
        user_source="Slide 12 of the Pharmacology deck states 0.5mg/kg.",
    )

    await apply_pipeline_correction(
        db_session,
        dispute.id,
        changed_component="prompt",
        description="Corrected dosage guidance in the pharmacology prompt template.",
    )

    # "auditable after the fact" - fetch it back fresh, as an auditor would, well after resolution.
    detail = await get_dispute_detail(dispute.id, db=db_session)

    assert str(detail.user_id) == disputing_user  # who disputed
    assert detail.claimed_error == "The dosage doesn't match the cited slide."  # what they claimed
    assert detail.user_source == "Slide 12 of the Pharmacology deck states 0.5mg/kg."  # what evidence
    assert detail.status == "resolved_valid"
    assert detail.resolved_at is not None
    assert detail.pipeline_change is not None
    assert detail.pipeline_change.changed_component == "prompt"  # what changed
    assert "Corrected dosage guidance" in detail.pipeline_change.description


@pytest.mark.asyncio
async def test_user_can_export_then_delete_their_own_mastery_stats(db_session):
    """NFR-003: long-term stats are exportable (readable in full) and deletable on request."""
    user_id = str(uuid.uuid4())
    category = TaxonomyCategory(name=f"Export Test {uuid.uuid4()}", version=1)
    db_session.add(category)
    await db_session.flush()

    await get_or_create_record(db_session, user_id=user_id, sub_category_id=category.id)

    # "export" - the frontend's stats page just serializes this list to a
    # downloadable file client-side, so full-fidelity read-back is the contract.
    exported = await list_for_user(db_session, user_id)
    assert len(exported) == 1
    assert str(exported[0].sub_category_id) == str(category.id)

    deleted_count = await delete_for_user(db_session, user_id)
    assert deleted_count == 1

    assert await list_for_user(db_session, user_id) == []
