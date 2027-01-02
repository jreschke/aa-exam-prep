"""
Dispute repository (T044). Constitution III/FR-005: submitting a dispute
immediately reverts the disputed question to 'warned' status (if it was
'confirmed') - a dispute in flight means the item can no longer be shown
as verified, regardless of how the dispute is eventually resolved.
"""

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import Dispute, Question, utc_now


async def create_dispute(
    db: AsyncSession,
    *,
    question_id: uuid.UUID,
    user_id: str,
    claimed_error: str,
    user_source: str,
    attempt_id: str | None = None,
) -> Dispute:
    question = await db.get(Question, question_id)
    if question is None:
        raise ValueError(f"no question with id {question_id}")

    version = question.version
    if attempt_id:
        version = await db.scalar(
            text("""
            SELECT a.version FROM quiz_answer a JOIN quiz_attempt t ON t.id=a.attempt_id
            WHERE t.id=:aid AND t.user_id=:uid AND a.question_id=:qid
        """),
            {"aid": uuid.UUID(attempt_id), "uid": uuid.UUID(user_id), "qid": question_id},
        )
        if version is None:
            raise ValueError("No matching answer")

    # Only 'confirmed' reverts. An 'excluded' question must never come back because of a dispute.
    if version == question.version and question.status == "confirmed":
        question.status = "warned"

    dispute = Dispute(
        question_version=version,
        question_id=question_id,
        user_id=uuid.UUID(user_id),
        claimed_error=claimed_error,
        user_source=user_source,
        status="open",
    )
    db.add(dispute)
    await db.commit()
    await db.refresh(dispute)
    return dispute


async def get_dispute(db: AsyncSession, dispute_id: uuid.UUID) -> Dispute | None:
    return await db.get(Dispute, dispute_id)


def mark_resolved(
    dispute: Dispute,
    *,
    status: str,
    resolution_notes: str | None,
    pipeline_change_id: uuid.UUID | None = None,
) -> None:
    """Updates the dispute in the current transaction. The caller commits."""
    dispute.status = status
    dispute.resolution_notes = resolution_notes
    dispute.pipeline_change_id = pipeline_change_id
    dispute.resolved_at = utc_now()
