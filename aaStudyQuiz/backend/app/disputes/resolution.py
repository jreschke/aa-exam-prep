"""
Dispute resolution flow (T046) and pipeline-correction logging (T047),
per Constitution III/FR-006 and VIII.

Resolution has two stages:
  1. `attempt_auto_check` - a best-effort automated check against the
     ingested source material already backing the disputed question's
     taxonomy category. This can only ever *support* routing (found a
     passage worth a human's attention, or found nothing), never
     auto-confirm a dispute outright - deciding whether a claimed error is
     actually an error is a judgment call FR-006 reserves for a human
     reviewer. When retrieval finds a relevant chunk, that's surfaced to
     the reviewer as a lead; when it finds nothing, the dispute still goes
     to human review (there's no "auto-reject" path).
  2. `apply_pipeline_correction` - once a human has validated the dispute,
     this records the actual prompt/retrieval/knowledge-base fix as a
     versioned `PipelineChange` row and links it back to the `Dispute`,
     satisfying the Constitution VIII audit requirement that a correction
     is never a silent edit.
"""

import uuid

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.disputes.repository import get_dispute, mark_resolved
from app.generation.retrieval import RetrievedChunk, retrieve_relevant_chunks
from app.models.orm import Dispute, PipelineChange, Question, ResourceChunk
from app.quiz_attempts.repository import invalidate_revision


class DisputeAlreadyResolvedError(Exception):
    pass


async def _get_open_dispute(db: AsyncSession, dispute_id: uuid.UUID) -> Dispute:
    dispute = await get_dispute(db, dispute_id)
    if dispute is None:
        raise ValueError(f"no dispute with id {dispute_id}")
    if dispute.status != "open":
        raise DisputeAlreadyResolvedError(f"dispute {dispute_id} is already {dispute.status}")
    return dispute


async def attempt_auto_check(db: AsyncSession, dispute_id: uuid.UUID) -> RetrievedChunk | None:
    """
    Searches all ingested chunks for the user's claimed source.
    Returns the best-matching chunk if
    the ingested material has anything relevant to check against, else
    None - in both cases the dispute still requires human review before
    being marked validated or rejected (FR-006 doesn't permit an automated
    system to unilaterally confirm an error).
    """
    dispute = await get_dispute(db, dispute_id)
    if dispute is None:
        raise ValueError(f"no dispute with id {dispute_id}")

    question = await db.get(Question, dispute.question_id)
    if question is None or question.taxonomy_category_id is None:
        return None

    chunks = await retrieve_relevant_chunks(
        db, question.taxonomy_category_id, top_k=1, query_override=dispute.user_source
    )
    return chunks[0] if chunks else None


async def apply_pipeline_correction(
    db: AsyncSession,
    dispute_id: uuid.UUID,
    *,
    changed_component: str,
    description: str,
    exclude_question: bool = False,
    remove_source_chunk: bool = False,
) -> PipelineChange:
    """
    Records a validated dispute's correction as a PipelineChange and marks
    the dispute resolved, linking the two (T047 / Constitution VIII).
    Only call this after a human reviewer has validated the dispute -
    it does not itself judge whether the claimed error is real.

    `exclude_question=True` is for a validated dispute with no in-place fix
    (the question wasn't grounded in a factual error to correct, it was
    grounded in something that was never gradable content at all - e.g. an
    agenda slide). Sets the question to 'excluded', which new quiz sessions
    don't serve. Leave False when the correction fixes the question in place
    instead.

    `remove_source_chunk=True` deletes the resource_chunk the question's
    citation points at (source_resource_id + locator) - for the "grounded
    in an administrative/non-content slide" case, so that chunk can't
    ground another question later. Older questions may carry a locator the
    LLM invented, which matches nothing - that's a silent no-op, not an
    error, since the question is still excluded either way. Usually
    paired with exclude_question=True (that's the whole "admin reference"
    scenario), but left independent in case a chunk needs removing without
    excluding its question, or vice versa.

    Everything here commits together, or not at all.
    """
    dispute = await _get_open_dispute(db, dispute_id)

    pipeline_change = PipelineChange(
        dispute_id=dispute_id,
        changed_component=changed_component,
        description=description,
    )
    db.add(pipeline_change)
    await db.flush()  # dispute.pipeline_change_id references this row, so it must exist first

    mark_resolved(
        dispute,
        status="resolved_valid",
        resolution_notes=description,
        pipeline_change_id=pipeline_change.id,
    )

    question = await db.get(
        Question, dispute.question_id, with_for_update=True, populate_existing=True
    )
    version = dispute.question_version or question.version
    await invalidate_revision(db,question.id,version,"Validated question dispute")
    if version != question.version:
        # A later edit is a separate revision. Do not withdraw or alter it.
        await db.commit()
        await db.refresh(pipeline_change)
        return pipeline_change
    # Invalidate any earlier pass, even if the correction was to the pipeline alone.
    question.version += 1
    question.review_state = "pending"
    if exclude_question:
        question.status = "excluded"
        question.generation_metadata = {
            k: v
            for k, v in question.generation_metadata.items()
            if k not in ("admin_hold", "held_back_pending_fix")
        }
    if remove_source_chunk:
        await db.execute(
            delete(ResourceChunk).where(
                ResourceChunk.source_resource_id
                == uuid.UUID(question.citation["source_resource_id"]),
                ResourceChunk.locator == question.citation["locator"],
            )
        )

    await db.commit()
    await db.refresh(pipeline_change)
    return pipeline_change


async def reject_dispute(db: AsyncSession, dispute_id: uuid.UUID, *, resolution_notes: str) -> None:
    """A human reviewer determined the claimed error does not hold up - no pipeline change."""
    dispute = await _get_open_dispute(db, dispute_id)
    mark_resolved(dispute, status="resolved_rejected", resolution_notes=resolution_notes)
    await db.commit()
