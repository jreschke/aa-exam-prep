"""
MasteryRecord repository (T049). Persists the per-user, per-sub-category
long-term tracking that app.mastery.evaluator (T050) and
app.mastery.retention (T051) reason about as pure functions.
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.mastery.evaluator import MasteryState, evaluate_pass, replay_topic
from app.models.orm import MasteryRecord, QuizAttempt


async def get_or_create_record(
    db: AsyncSession, *, user_id: str, sub_category_id: uuid.UUID
) -> MasteryRecord:
    stmt = select(MasteryRecord).where(
        MasteryRecord.user_id == uuid.UUID(user_id), MasteryRecord.sub_category_id == sub_category_id
    )
    result = await db.execute(stmt)
    record = result.scalar_one_or_none()
    if record is not None:
        return record

    record = MasteryRecord(user_id=uuid.UUID(user_id), sub_category_id=sub_category_id)
    db.add(record)
    await db.commit()
    await db.refresh(record)
    return record


async def list_for_user(db: AsyncSession, user_id: str) -> list[MasteryRecord]:
    stmt = (
        select(MasteryRecord)
        .execution_options(populate_existing=True)
        .where(MasteryRecord.user_id == uuid.UUID(user_id))
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def delete_for_user(db: AsyncSession, user_id: str) -> int:
    """Deletes all of a user's long-term stats (NFR-003): mastery and quiz history, together."""
    await db.execute(
        text("DELETE FROM active_quiz_session WHERE state::jsonb->>'user_id'=:uid"), {"uid": user_id}
    )
    await lock_progress(db, user_id)
    result = await db.execute(delete(MasteryRecord).where(MasteryRecord.user_id == uuid.UUID(user_id)))
    await db.execute(delete(QuizAttempt).where(QuizAttempt.user_id == uuid.UUID(user_id)))
    await db.commit()
    return result.rowcount or 0


async def record_pass_result(
    db: AsyncSession,
    *,
    user_id: str,
    sub_category_id: uuid.UUID,
    pass_was_perfect: bool,
    questions_in_pass: int,
    correct_in_pass: int,
) -> MasteryRecord:
    """
    Called once a full pass through a sub-category's question pool
    completes (FR-014). Updates attempts/correct_count for the pass and
    runs the pure evaluate_pass state machine to update
    consecutive_full_passes/mastery_status. correct_count reflects actual
    correct answers regardless of pass_was_perfect - it's the accuracy
    stat shown on the stats page, a separate concern from the mastery
    streak (pass_was_perfect only gates consecutive_full_passes/mastery_status).
    """
    record = await get_or_create_record(db, user_id=user_id, sub_category_id=sub_category_id)

    state = evaluate_pass(
        MasteryState(
            consecutive_full_passes=record.consecutive_full_passes, mastery_status=record.mastery_status
        ),
        pass_was_perfect,
    )

    record.attempts += questions_in_pass
    record.correct_count += correct_in_pass
    record.consecutive_full_passes = state.consecutive_full_passes
    record.mastery_status = state.mastery_status
    record.last_attempt_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(record)
    return record


async def set_retention_preference(
    db: AsyncSession, *, user_id: str, sub_category_id: uuid.UUID, preference: str
) -> MasteryRecord:
    record = await get_or_create_record(db, user_id=user_id, sub_category_id=sub_category_id)
    record.retention_preference = preference
    await db.commit()
    await db.refresh(record)
    return record


async def lock_progress(db, user_id):
    # Serialize resets, grading and score adjustments for the same learner only.
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:uid, 0))"), {"uid": str(user_id)})


async def rebuild_topic(db, user_id, topic):
    params = {"uid": uuid.UUID(str(user_id)), "topic": topic}
    baseline = await db.scalar(
        text("""
        INSERT INTO mastery_record(user_id,sub_category_id,history_baseline)
        VALUES (:uid,:topic,jsonb_build_object('attempts',0,'correct',0,'streak',0,'last',null))
        ON CONFLICT (user_id,sub_category_id) DO UPDATE SET history_baseline=coalesce(
            mastery_record.history_baseline,jsonb_build_object('attempts',mastery_record.attempts,
            'correct',mastery_record.correct_count,'streak',mastery_record.consecutive_full_passes,
            'last',mastery_record.last_attempt_at))
        RETURNING history_baseline
    """),
        params,
    )
    events = await db.execute(
        text("""
        SELECT a.attempt_id,a.original_correct,a.full_pass,a.answered_at,i.version IS NULL AS valid
        FROM quiz_answer a JOIN quiz_attempt t ON t.id=a.attempt_id
        LEFT JOIN invalid_revision i USING(question_id,version)
        WHERE t.user_id=:uid AND a.sub_category_id=:topic ORDER BY a.id
    """),
        params,
    )
    updated = replay_topic(baseline, events)
    await db.execute(
        text("""
        UPDATE mastery_record SET attempts=:attempts,correct_count=:correct,
          consecutive_full_passes=:streak,mastery_status=:status,
          last_attempt_at=CAST(CAST(:last AS text) AS timestamptz),updated_at=now()
        WHERE user_id=:uid AND sub_category_id=:topic
    """),
        {**params, **updated},
    )
