"""
One-off: runs the LLM judge (Claude Sonnet 5, app/evaluation/judge.py)
against persisted questions that don't have a 'model'-source evaluation
yet, and persists each verdict via the same create_evaluation repository
function the /questions/{id}/ratings endpoint uses.

USAGE:
    python -m scripts.run_judge --limit 5
"""
import argparse
import asyncio

from sqlalchemy import select

from app.db import get_db
from app.evaluation.judge import judge_question
from app.evaluation.repository import create_evaluation
from app.models.orm import Question, QuestionEvaluation


async def run(limit: int | None) -> None:
    db_gen = get_db()
    db = await anext(db_gen)

    already_judged = select(QuestionEvaluation.question_id).where(QuestionEvaluation.source == "model")
    stmt = select(Question).where(Question.id.not_in(already_judged))
    if limit:
        stmt = stmt.limit(limit)
    result = await db.execute(stmt)
    questions = result.scalars().all()
    print(f"Judging {len(questions)} question(s)...")

    judged = 0
    for question in questions:
        try:
            verdict = judge_question(
                stem=question.stem,
                options=question.options,
                explanation=question.explanation,
                citation_locator=question.citation.get("locator", ""),
            )
        except Exception as exc:  # malformed judge JSON, API error, etc. - skip and keep going
            print(f"  skipped {question.id}: {exc}")
            continue

        await create_evaluation(
            db,
            question_id=question.id,
            source="model",
            model_name=verdict.model,
            prompt_template_id=verdict.prompt_template_id,
            is_administrative=verdict.is_administrative,
            has_incorrect_answer=verdict.has_incorrect_answer,
            too_easy=verdict.too_easy,
            poorly_written=verdict.poorly_written,
            quality_score=verdict.quality_score,
            reasoning=verdict.reasoning,
        )
        judged += 1
        print(f"  {judged}/{len(questions)} judged (question {question.id}, score={verdict.quality_score})")

    print(f"done - {judged}/{len(questions)} judged")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()
    asyncio.run(run(args.limit))


if __name__ == "__main__":
    main()
