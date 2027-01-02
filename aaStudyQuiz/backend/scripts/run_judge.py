"""Preview a balanced batch locally. --apply runs paid checks and stores versioned decisions."""

import argparse
import asyncio
from collections import Counter

from sqlalchemy import func, select

from app.config import settings
from app.db import _session_maker
from app.evaluation.review import review_one
from app.models.orm import Question


async def batch(db, limit):
    # Count completed work as well so small successive batches rotate across topics.
    topic = Question.taxonomy_category_id
    waiting = Question.review_state.in_(["legacy", "pending"])
    ranked = select(
        Question.id,
        Question.version,
        topic,
        waiting.label("waiting"),
        func.row_number()
        .over(
            partition_by=topic,
            order_by=(
                waiting,
                Question.review_state == "legacy",
                Question.status == "excluded",
                Question.id,
            ),
        )
        .label("rank"),
    ).subquery()
    return (
        await db.execute(
            select(ranked.c.id, ranked.c.version)
            .where(ranked.c.waiting)
            .order_by(ranked.c.rank, ranked.c.taxonomy_category_id)
            .limit(limit)
        )
    ).all()


async def run(limit, apply=False):
    async with _session_maker() as db:
        rows = await batch(db, limit)
        await db.commit()
        if not apply:
            print(f"Preview only: {len(rows)} revisions queued. No API calls or writes.")
            return
        if not settings.review_model or not settings.anthropic_api_key:
            raise ValueError("Configure REVIEW_MODEL and ANTHROPIC_API_KEY before applying")
        counts = Counter()
        for qid, version in rows:
            # SDK retries transient errors. Stop on exhaustion or malformed output.
            outcome = await review_one(db, qid, version)
            counts[outcome] += 1
            print(dict(counts), flush=True)
            if counts["held"] >= 3:
                print("Batch paused after three holds. Check topic coverage before continuing.")
                break


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, choices=range(1, 26), default=5)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    asyncio.run(run(args.limit, args.apply))
