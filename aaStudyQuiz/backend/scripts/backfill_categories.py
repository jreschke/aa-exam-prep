"""
Runs scripts.generate_batch.run_batch over every sub-category below a
question-count threshold - the recurring "populate/top-up the question
bank" operation, e.g. after a bulk ingest adds a lot of new source
material. Skips categories already at or above the threshold, so it's
safe to re-run after generate_batch.py tops up a category by hand.

USAGE:
    python -m scripts.backfill_categories --count 5
    python -m scripts.backfill_categories --count 5 --min-existing 5  # only categories below this get topped up
"""
import argparse
import asyncio

from sqlalchemy import func, select

from app.db import get_db
from app.models.orm import Question, TaxonomyCategory
from scripts.generate_batch import run_batch


async def backfill(count: int, min_existing: int) -> None:
    db_gen = get_db()
    db = await anext(db_gen)

    result = await db.execute(
        select(TaxonomyCategory).where(TaxonomyCategory.parent_id.isnot(None)).order_by(TaxonomyCategory.name)
    )
    subcategories = result.scalars().all()

    for i, category in enumerate(subcategories, 1):
        existing = await db.execute(select(func.count(Question.id)).where(Question.taxonomy_category_id == category.id))
        existing_count = existing.scalar()
        if existing_count >= min_existing:
            print(f"[{i}/{len(subcategories)}] skipping {category.name!r} - already has {existing_count} questions")
            continue

        print(f"[{i}/{len(subcategories)}] generating {count} for {category.name!r} (has {existing_count})")
        await run_batch(category.id, category.name, count)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--count", type=int, default=5, help="Questions to generate per under-populated category")
    parser.add_argument(
        "--min-existing", type=int, default=1, help="Categories with at least this many questions are skipped"
    )
    args = parser.parse_args()

    asyncio.run(backfill(args.count, args.min_existing))


if __name__ == "__main__":
    main()
