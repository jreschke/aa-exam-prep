"""One eligibility rule for sampling, display and grading."""

import uuid
from collections import defaultdict

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import Dispute, Question


def eligible():
    open_dispute = (
        select(Dispute.id)
        .where(
            Dispute.question_id == Question.id,
            Dispute.status == "open",
            (Dispute.question_version == Question.version) | Dispute.question_version.is_(None),
        )
        .exists()
    )
    return (
        Question.status.in_(["warned", "confirmed"])
        & Question.review_state.in_(["legacy", "passed", "human"])
        & ~open_dispute
        & text(
            "NOT EXISTS (SELECT 1 FROM invalid_revision iv WHERE iv.question_id=question.id AND iv.version=question.version)"
        )
    )


async def get_question_ids_by_category(
    db: AsyncSession, category_ids: list[uuid.UUID] | None = None, *, metadata=None
) -> dict[str, list[str]]:
    """Servable question ids per category. Ids only, so starting a quiz never loads whole questions."""
    stmt = select(
        Question.id, Question.taxonomy_category_id, Question.version, Question.is_all_none_of_above
    ).where(eligible())
    if category_ids is not None:
        stmt = stmt.where(Question.taxonomy_category_id.in_(category_ids))

    ids_by_category: dict[str, list[str]] = defaultdict(list)
    for question_id, category_id, version, special in (await db.execute(stmt)).all():
        if metadata is not None:
            metadata[str(question_id)] = {"topic": str(category_id), "version": version, "special": special}
        ids_by_category[str(category_id)].append(str(question_id))
    return ids_by_category


async def get_question(db: AsyncSession, question_id: uuid.UUID) -> Question | None:
    stmt = (
        select(Question)
        .where(Question.id == question_id, eligible())
        .execution_options(populate_existing=True)
        .with_for_update(read=True)
    )
    return await db.scalar(stmt)
