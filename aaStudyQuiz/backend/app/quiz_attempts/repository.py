"""
QuizAttempt repository. Persists a summary row once a quiz session
completes (see app.quiz.routes.submit_answer's session_complete branch) so
the Home screen has real per-session history to show, instead of nothing -
session state itself lives only in Redis and is discarded per FR-019.
"""
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import QuizAttempt


async def record_attempt(
    db: AsyncSession,
    *,
    user_id: str,
    mode: str,
    category_ids: list[uuid.UUID],
    category_label: str,
    total_questions: int,
    correct_count: int,
) -> QuizAttempt:
    attempt = QuizAttempt(
        user_id=uuid.UUID(user_id),
        mode=mode,
        category_ids=category_ids,
        category_label=category_label,
        total_questions=total_questions,
        correct_count=correct_count,
    )
    db.add(attempt)
    await db.commit()
    await db.refresh(attempt)
    return attempt


async def list_recent_for_user(db: AsyncSession, user_id: str, limit: int = 20) -> list[QuizAttempt]:
    stmt = (
        select(QuizAttempt)
        .where(QuizAttempt.user_id == uuid.UUID(user_id))
        .order_by(QuizAttempt.completed_at.desc())
        .limit(limit)
    )
    result = await db.execute(stmt)
    return list(result.scalars().all())


def build_category_label(category_ids: list[str], names_by_id: dict[str, str]) -> str:
    if not category_ids:
        return "Comprehensive quiz"
    names = [names_by_id.get(cid, "Unknown category") for cid in category_ids]
    if len(names) == 1:
        return names[0]
    return f"{names[0]} + {len(names) - 1} more"
