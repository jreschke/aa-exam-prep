"""
One-off: applies judge feedback to the freshly-generated (MedEmbed) batch.
Two phases:
  1. Questions flagged is_administrative -> excluded (not fixable content,
     same as the dispute-resolution exclude_question path - see
     app/disputes/resolution.py's docstring for why "grounded in something
     that was never gradable content" gets excluded rather than edited).
  2. Everything else flagged (has_incorrect_answer / too_easy /
     poorly_written) -> repaired via app/evaluation/fixer.py and updated
     in place (version bumped, generation_metadata records the fix
     alongside the original generation info - Constitution's Content
     Pipeline Constraints require logging model+template for anything an
     LLM generates OR corrects).

Safe to re-run: already-fixed questions are skipped. If a fix fails on a
question flagged has_incorrect_answer, that question is excluded so students
don't see a known-wrong answer; a later successful retry restores it.
Questions excluded for any other reason (e.g. a dispute) are left alone.

USAGE:
    python -m scripts.run_fix [--limit N]
    python -m scripts.run_fix --ids-file path/to/ids.txt  # retry a specific
        # set of previously-skipped question ids (one UUID per line)
"""
import argparse
import asyncio
import uuid

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import select

from app.db import get_db
from app.evaluation.fixer import fix_question
from app.generation.validator import ValidationError, validate_single
from app.models.orm import Question, QuestionEvaluation, TaxonomyCategory
from app.models.schemas import Citation, GenerationMetadata, QuestionCandidate, QuestionOption

HELD_BACK_KEY = "held_back_pending_fix"


def _needs_fix(question) -> bool:
    if "fixed_by_model" in question.generation_metadata:
        return False
    return question.status != "excluded" or bool(question.generation_metadata.get(HELD_BACK_KEY))


async def _skip(db, question, evaluation, message: str) -> None:
    print(message, flush=True)
    if evaluation.has_incorrect_answer and question.status != "excluded":
        question.status = "excluded"
        question.generation_metadata = {**question.generation_metadata, HELD_BACK_KEY: True}
        await db.commit()
        print(f"    held back {question.id}: its answer was flagged as wrong", flush=True)


async def exclude_administrative(db) -> int:
    result = await db.execute(
        select(Question)
        .join(QuestionEvaluation, QuestionEvaluation.question_id == Question.id)
        .where(QuestionEvaluation.source == "model", QuestionEvaluation.is_administrative.is_(True))
    )
    questions = result.scalars().unique().all()
    for q in questions:
        q.status = "excluded"
    await db.commit()
    return len(questions)


async def run_fixes(db, limit: int | None, ids: list[uuid.UUID] | None = None) -> tuple[int, int]:
    stmt = (
        select(Question, QuestionEvaluation)
        .join(QuestionEvaluation, QuestionEvaluation.question_id == Question.id)
        .where(
            QuestionEvaluation.source == "model",
            QuestionEvaluation.is_administrative.is_(False),
            (
                QuestionEvaluation.has_incorrect_answer.is_(True)
                | QuestionEvaluation.too_easy.is_(True)
                | QuestionEvaluation.poorly_written.is_(True)
            ),
        )
        .order_by(QuestionEvaluation.created_at.desc())
    )
    if ids:
        stmt = stmt.where(Question.id.in_(ids))
    result = await db.execute(stmt)

    # Newest verdict per question, so a question judged twice isn't fixed twice.
    newest: dict[uuid.UUID, tuple] = {}
    for question, evaluation in result.all():
        if question.id not in newest and _needs_fix(question):
            newest[question.id] = (question, evaluation)
    rows = list(newest.values())[:limit]
    print(f"Fixing {len(rows)} flagged question(s)...", flush=True)

    fixed = 0
    for i, (question, evaluation) in enumerate(rows, 1):
        category = await db.get(TaxonomyCategory, question.taxonomy_category_id)
        category_name = category.name if category else ""

        try:
            result_ = await fix_question(db, question, evaluation, category_name)
            if result_ is None:
                message = f"  [{i}/{len(rows)}] skipped {question.id}: no source chunk found to ground the fix"
                await _skip(db, question, evaluation, message)
                continue

            candidate = QuestionCandidate(
                stem=result_.stem,
                options=[QuestionOption(**opt) for opt in result_.options],
                explanation=result_.explanation,
                citation=Citation(
                    source_resource_id=question.citation["source_resource_id"],
                    locator=question.citation["locator"],
                    primekg_node_ids=question.citation.get("primekg_node_ids", []),
                ),
                taxonomy_category_id=str(question.taxonomy_category_id),
                generation_metadata=GenerationMetadata(
                    model=question.generation_metadata.get("model", ""),
                    model_version=question.generation_metadata.get("model_version", ""),
                    prompt_template_id=question.generation_metadata.get("prompt_template_id", ""),
                    embedding_model=question.generation_metadata.get("embedding_model", ""),
                ),
                is_all_none_of_above=result_.is_all_none_of_above,
            )
            validate_single(candidate)
        except (PydanticValidationError, ValidationError) as exc:
            message = f"  [{i}/{len(rows)}] skipped {question.id}: fix failed validation: {exc}"
            await _skip(db, question, evaluation, message)
            continue
        except Exception as exc:  # malformed JSON, API error, etc.
            await _skip(db, question, evaluation, f"  [{i}/{len(rows)}] skipped {question.id}: {exc}")
            continue

        question.stem = candidate.stem
        question.options = [opt.model_dump() for opt in candidate.options]
        question.explanation = candidate.explanation
        question.citation = candidate.citation.model_dump()
        question.is_all_none_of_above = candidate.is_all_none_of_above
        question.version += 1
        if question.generation_metadata.get(HELD_BACK_KEY):
            question.status = "warned"
        question.generation_metadata = {
            **{k: v for k, v in question.generation_metadata.items() if k != HELD_BACK_KEY},
            "fixed_by_model": result_.model,
            "fixed_prompt_template_id": result_.prompt_template_id,
        }
        await db.commit()
        fixed += 1
        if fixed % 25 == 0:
            print(f"  [{i}/{len(rows)}] fixed so far: {fixed}", flush=True)

    return fixed, len(rows)


async def main(limit: int | None, ids: list[uuid.UUID] | None) -> None:
    db_gen = get_db()
    db = await anext(db_gen)

    if not ids:
        excluded = await exclude_administrative(db)
        print(f"Excluded {excluded} administrative question(s).", flush=True)

    fixed, total = await run_fixes(db, limit, ids)
    print(f"done - {fixed}/{total} fixed", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--ids-file", type=str, default=None, help="path to a file of question UUIDs, one per line")
    args = parser.parse_args()

    id_list = None
    if args.ids_file:
        with open(args.ids_file) as f:
            id_list = [uuid.UUID(line.strip()) for line in f if line.strip()]

    asyncio.run(main(args.limit, id_list))
