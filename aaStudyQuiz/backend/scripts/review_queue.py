"""Process only explicit dashboard requests. No general question bank sampling."""

import argparse
import asyncio
from types import SimpleNamespace

from sqlalchemy import select, text

from app.admin.reviews import permitted
from app.db import _session_maker
from app.evaluation.fixer import _find_source_text, fix_question
from app.evaluation.judge import require_review_credentials
from app.evaluation.review import assess, digest, save_decision, valid_choices
from app.models.orm import Question, QuestionEvaluation, TaxonomyCategory
from app.quiz_attempts.repository import invalidate_revision


async def claim(db):
    await db.execute(text("""
        INSERT INTO review_worker(singleton) VALUES(true)
        ON CONFLICT(singleton) DO UPDATE SET last_seen=now()
    """))
    # Never automatically repeat a paid operation after a worker crash.
    await db.execute(text("""
      UPDATE review_request SET state='failed',updated_at=now()
      WHERE state='running' AND updated_at<now()-interval '15 minutes'
    """))
    job = (await db.execute(text("""
      UPDATE review_request SET state='running',updated_at=now() WHERE id=(
        SELECT id FROM review_request WHERE state='queued'
        ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED
      ) RETURNING id,question_id,version,action
    """))).one_or_none()
    await db.commit()
    return job


async def finish(db, job, state, version=None):
    await db.execute(
        text("""
        UPDATE review_request SET state=:state,result_version=:version,updated_at=now()
        WHERE id=:id AND state='running'
    """),
        dict(id=job.id, state=state, version=version),
    )
    await db.commit()
    return state


async def process(db, job):
    q = await db.get(Question, job.question_id, populate_existing=True)
    if q.version != job.version or job.action not in await permitted(db, q):
        return await finish(db, job, "stale")
    initial = q.review_state
    passage = await _find_source_text(db, q.citation)
    draft = SimpleNamespace(
        stem=q.stem,
        options=q.options,
        explanation=q.explanation,
        citation=q.citation,
        generation_metadata=q.generation_metadata,
    )
    fix = None
    if job.action == "correct":
        evaluation = await db.scalar(
            select(QuestionEvaluation).where(
                QuestionEvaluation.question_id == q.id,
                QuestionEvaluation.question_version == job.version,
                QuestionEvaluation.decision == "held",
            )
        )
        if not passage or evaluation.passage_hash != digest(passage):
            return await finish(db, job, "stale")
        topic = await db.get(TaxonomyCategory, q.taxonomy_category_id)
        fix = await fix_question(db, q, evaluation, topic.name)
        if not fix or not valid_choices(fix.options) or not fix.stem.strip() or not fix.explanation.strip():
            raise ValueError("Invalid correction")
        if (q.stem, q.options, q.explanation) == (fix.stem, fix.options, fix.explanation):
            raise ValueError("Unchanged correction")
        draft.stem, draft.options, draft.explanation = fix.stem, fix.options, fix.explanation
        draft.generation_metadata = {
            **q.generation_metadata,
            "fixed_by_model": fix.model,
            "fixed_prompt_template_id": fix.prompt_template_id,
        }
    await db.commit()
    result = assess(draft, passage)
    q = await db.scalar(
        select(Question)
        .where(Question.id == job.question_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    running = await db.scalar(
        text("SELECT state FROM review_request WHERE id=:id FOR UPDATE"), {"id": job.id}
    )
    if (
        running != "running"
        or q.version != job.version
        or q.review_state != initial
        or job.action not in await permitted(db, q)
        or await _find_source_text(db, q.citation) != passage
    ):
        return await finish(db, job, "stale")
    if fix:
        evaluation.repair_attempts += 1
        q.stem, q.options, q.explanation = draft.stem, draft.options, draft.explanation
        q.is_all_none_of_above = fix.is_all_none_of_above
        q.generation_metadata = draft.generation_metadata
    if initial == "held":
        # Preserve the old decision and evidence, even for a text-identical recheck.
        q.version += 1
        await db.flush()
        await db.refresh(q)
    decision = await save_decision(db, q, passage, *result)
    # A retry creates a fresh decision on identical content. If it proves
    # an error, the older displayed version must also leave scoring.
    if (
        initial == "held"
        and not fix
        and await db.scalar(
            text("SELECT 1 FROM invalid_revision WHERE question_id=:q AND version=:v"),
            {"q": q.id, "v": q.version},
        )
    ):
        await invalidate_revision(db, q.id, job.version, "Source recheck found an invalid question or answer")
    return await finish(db, job, decision, q.version)


async def run(watch):
    require_review_credentials()
    while True:
        try:
            await process_next(watch)
        except Exception as exc:
            if not watch:
                raise
            print("Worker disconnected. Retrying in 30 seconds.", type(exc).__name__, flush=True)
        if not watch:
            return
        await asyncio.sleep(30)


async def process_next(watch):
    async with _session_maker() as db:
        job = await claim(db)
        if job:
            try:
                print(job.action, await process(db, job), flush=True)
            except Exception as exc:
                await db.rollback()
                await finish(db, job, "failed")
                print("Request failed. Check model access and source.", type(exc).__name__, flush=True)
        elif not watch:
            print("No dashboard requests waiting.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--watch", action="store_true", help="Poll for explicit requests until Ctrl+C")
    try:
        asyncio.run(run(parser.parse_args().watch))
    except KeyboardInterrupt:
        print("Stopped.")
