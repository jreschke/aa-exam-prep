"""
Question evaluation repository. Combines optional human ratings (submitted
from the post-answer quiz screen) and automated LLM-judge scoring in one
table/function - see migrations/010_question_evaluation.sql for why a
single table with a `source` discriminator instead of two.
"""
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import Question, QuestionEvaluation


async def create_evaluation(
    db: AsyncSession,
    *,
    question_id: uuid.UUID,
    source: str,
    user_id: uuid.UUID | None = None,
    model_name: str | None = None,
    prompt_template_id: str | None = None,
    is_administrative: bool = False,
    has_incorrect_answer: bool = False,
    too_easy: bool = False,
    poorly_written: bool = False,
    quality_score: int | None = None,
    reasoning: str | None = None,
) -> QuestionEvaluation:
    question = await db.get(Question, question_id)
    if question is None:
        raise ValueError(f"no question with id {question_id}")

    evaluation = QuestionEvaluation(
        question_id=question_id,
        question_version=question.version,
        source=source,
        user_id=user_id,
        model_name=model_name,
        prompt_template_id=prompt_template_id,
        is_administrative=is_administrative,
        has_incorrect_answer=has_incorrect_answer,
        too_easy=too_easy,
        poorly_written=poorly_written,
        quality_score=quality_score,
        reasoning=reasoning,
    )
    db.add(evaluation)
    await db.commit()
    await db.refresh(evaluation)
    return evaluation
