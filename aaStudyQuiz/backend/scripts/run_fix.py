"""Repair held revisions only. A successful edit still requires an independent source review."""

import argparse
import asyncio
import uuid

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy import select, update

from app.db import _session_maker
from app.evaluation.fixer import fix_question
from app.generation.validator import ValidationError, validate_single
from app.models.orm import Question, QuestionEvaluation, TaxonomyCategory
from app.models.schemas import Citation, GenerationMetadata, QuestionCandidate, QuestionOption


async def claim_repair(db, evaluation):
    stmt = (
        update(QuestionEvaluation)
        .where(QuestionEvaluation.id == evaluation.id, QuestionEvaluation.repair_attempts < 2)
        .values(repair_attempts=QuestionEvaluation.repair_attempts + 1)
    )
    claimed = (await db.execute(stmt)).rowcount
    await db.commit()
    return claimed == 1


async def current_revision(db, question, evaluation):
    from app.evaluation.fixer import _find_source_text
    from app.evaluation.review import digest

    current = await db.scalar(
        select(Question)
        .where(
            Question.id == question.id,
            Question.version == evaluation.question_version,
            Question.review_state == "held",
            Question.status != "excluded",
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        not current
        or digest(await _find_source_text(db, current.citation)) != evaluation.passage_hash
    ):
        await db.commit()
        return False
    return True


async def run_fixes(db, limit: int | None, ids: list[uuid.UUID] | None = None) -> tuple[int, int]:
    stmt = (
        select(Question, QuestionEvaluation)
        .join(QuestionEvaluation, QuestionEvaluation.question_id == Question.id)
        .where(
            QuestionEvaluation.source == "model",
            QuestionEvaluation.is_administrative.is_(False),
            QuestionEvaluation.question_version == Question.version,
            QuestionEvaluation.decision == "held",
            QuestionEvaluation.passage_hash.is_not(None),
            QuestionEvaluation.repair_attempts < 2,
            Question.review_state == "held",
            Question.status != "excluded",
        )
        .order_by(QuestionEvaluation.created_at.desc())
    )
    if ids is not None:
        stmt = stmt.where(Question.id.in_(ids))
    result = await db.execute(stmt)

    # Newest verdict per question, so a question judged twice isn't fixed twice.
    newest: dict[uuid.UUID, tuple] = {}
    for question, evaluation in result.all():
        if (
            question.id not in newest
            and question.status != "excluded"
            and "fixed_by_model" not in question.generation_metadata
        ):
            newest[question.id] = (question, evaluation)
    rows = list(newest.values())[:limit]
    print(f"Fixing {len(rows)} flagged question(s)...", flush=True)

    fixed = 0
    for i, (question, evaluation) in enumerate(rows, 1):
        category = await db.get(TaxonomyCategory, question.taxonomy_category_id)
        category_name = category.name if category else ""

        if not await claim_repair(db, evaluation):
            continue
        try:
            result_ = await fix_question(db, question, evaluation, category_name)
            if result_ is None:
                message = f"  [{i}/{len(rows)}] skipped {question.id}: no source chunk found to ground the fix"
                print(message)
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
        except (PydanticValidationError, ValidationError, ValueError):
            print("Invalid correction, leaving revision held.")
            continue
        except Exception:
            print("Repair unavailable, leaving revision held.")
            break

        if not await current_revision(db, question, evaluation):
            continue
        question.stem = candidate.stem
        question.options = [opt.model_dump() for opt in candidate.options]
        question.explanation = candidate.explanation
        question.is_all_none_of_above = candidate.is_all_none_of_above
        question.version += 1
        question.review_state = "pending"
        question.generation_metadata = {
            **question.generation_metadata,
            "fixed_by_model": result_.model,
            "fixed_prompt_template_id": result_.prompt_template_id,
        }
        await db.commit()
        fixed += 1
        if fixed % 25 == 0:
            print(f"  [{i}/{len(rows)}] fixed so far: {fixed}", flush=True)

    return fixed, len(rows)


async def main(limit: int | None, ids: list[uuid.UUID] | None) -> None:
    async with _session_maker() as db:
        fixed, total = await run_fixes(db, limit, ids)
        print(f"done - {fixed}/{total} awaiting review")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, choices=range(1, 26), default=5)
    parser.add_argument(
        "--ids-file", type=str, default=None, help="path to a file of question UUIDs, one per line"
    )
    parser.add_argument("--apply", action="store_true", required=True, help="Run paid repairs")
    args = parser.parse_args()

    id_list = None
    if args.ids_file:
        with open(args.ids_file) as f:
            id_list = [uuid.UUID(line.strip()) for line in f if line.strip()]

    asyncio.run(main(args.limit, id_list))
