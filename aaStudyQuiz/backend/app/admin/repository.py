"""
What an admin reviews: open disputes, and questions the admin flagged. Hiding a
question records its previous status under generation_metadata.admin_hold, so
restoring puts back exactly what was there. This marker is separate from the
citation script's citation_hold, so neither process can undo the other.
"""
import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import Dispute, Question, QuestionEvaluation

ADMIN_HOLD_KEY = "admin_hold"


async def list_open_disputes(db: AsyncSession) -> list[tuple[Dispute, Question]]:
    stmt = (
        select(Dispute, Question)
        .join(Question, Question.id == Dispute.question_id)
        .where(Dispute.status == "open")
        .order_by(Dispute.created_at)
    )
    return [tuple(row) for row in (await db.execute(stmt)).all()]


async def list_flagged_by(db: AsyncSession, user_id: str, limit: int = 200) -> list[tuple[Question, QuestionEvaluation]]:
    """The admin's own administrative / wrong-answer flags, newest first, one row per question."""
    stmt = (
        select(Question, QuestionEvaluation)
        .join(QuestionEvaluation, QuestionEvaluation.question_id == Question.id)
        .where(
            Question.review_state != "deleted",
            or_(QuestionEvaluation.question_version == Question.version,
                QuestionEvaluation.question_version.is_(None) & (Question.review_state != "human")),
            QuestionEvaluation.source == "human",
            QuestionEvaluation.user_id == uuid.UUID(user_id),
            or_(QuestionEvaluation.is_administrative.is_(True), QuestionEvaluation.has_incorrect_answer.is_(True)),
        )
        .order_by(QuestionEvaluation.created_at.desc())
    )
    newest: dict = {}
    for question, evaluation in (await db.execute(stmt)).all():
        newest.setdefault(question.id, (question, evaluation))
    return list(newest.values())[:limit]


def is_hidden_by_admin(question: Question) -> bool:
    return ADMIN_HOLD_KEY in question.generation_metadata


async def hide_question(db: AsyncSession, question_id: uuid.UUID, reason: str) -> Question:
    """Takes a question out of new quizzes. A question already excluded for any reason is left as it is."""
    question = await db.get(Question, question_id)
    if question is None:
        raise ValueError(f"no question with id {question_id}")
    if question.status != "excluded":
        question.generation_metadata = {
            **question.generation_metadata,
            ADMIN_HOLD_KEY: {"previous_status": question.status, "reason": reason},
        }
        question.status = "excluded"
        await db.commit()
    return question


async def restore_question(db: AsyncSession, question_id: uuid.UUID) -> Question:
    """Undoes hide_question. Questions excluded for other reasons (disputes, the citation check) stay excluded."""
    question = await db.get(Question, question_id)
    if question is None:
        raise ValueError(f"no question with id {question_id}")
    hold = question.generation_metadata.get(ADMIN_HOLD_KEY)
    if hold:
        question.status = hold["previous_status"]
        question.generation_metadata = {k: v for k, v in question.generation_metadata.items() if k != ADMIN_HOLD_KEY}
        await db.commit()
    return question
