"""
Quiz repository (supports T040/T042). "Servable" means status is 'warned' or
'confirmed' (both ship to users per Constitution III; 'warned' just carries
the disclaimer). 'excluded' questions are never served to a new session.
"""
import uuid
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import Question


async def get_question_ids_by_category(
    db: AsyncSession, category_ids: list[uuid.UUID] | None = None
) -> dict[str, list[str]]:
    """Servable question ids per category. Ids only, so starting a quiz never loads whole questions."""
    stmt = select(Question.id, Question.taxonomy_category_id).where(Question.status.in_(["warned", "confirmed"]))
    if category_ids is not None:
        stmt = stmt.where(Question.taxonomy_category_id.in_(category_ids))

    ids_by_category: dict[str, list[str]] = defaultdict(list)
    for question_id, category_id in (await db.execute(stmt)).all():
        ids_by_category[str(category_id)].append(str(question_id))
    return ids_by_category


async def get_question(db: AsyncSession, question_id: uuid.UUID) -> Question | None:
    return await db.get(Question, question_id)
