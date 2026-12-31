"""
One-off: scripts/run_fix.py (before validate_single gained option-shape
checks) appended a spurious 5th option to some questions it "fixed" -
duplicate id, blank id, or blank text - which the quiz UI then rendered as
extra/duplicate green highlights. Confirmed against production: every
affected row has options[0:4] == valid distinct a/b/c/d options with
exactly one correct answer, and the spurious 5th is never the correct one -
so the repair is a safe truncation, not a re-fix.

USAGE:
    python -m scripts.repair_stray_options [--dry-run]
"""
import argparse
import asyncio

from sqlalchemy import select

from app.db import get_db
from app.models.orm import Question

EXPECTED_IDS = ["a", "b", "c", "d"]


def _is_safe_to_truncate(options: list[dict]) -> bool:
    if len(options) != 5:
        return False
    first_four = options[:4]
    if [o.get("id") for o in first_four] != EXPECTED_IDS:
        return False
    if any(not (o.get("text") or "").strip() for o in first_four):
        return False
    if sum(1 for o in first_four if o.get("is_correct")) != 1:
        return False
    if options[4].get("is_correct"):
        return False
    return True


async def main(dry_run: bool) -> None:
    db_gen = get_db()
    db = await anext(db_gen)

    result = await db.execute(select(Question).where(Question.version > 1))
    questions = result.scalars().all()

    fixed = 0
    skipped = 0
    for question in questions:
        if len(question.options) == 4:
            continue
        if not _is_safe_to_truncate(question.options):
            print(f"  skipped {question.id}: options don't match the known-safe pattern, needs manual review")
            skipped += 1
            continue
        print(f"  {'would fix' if dry_run else 'fixed'} {question.id}: {len(question.options)} -> 4 options")
        if not dry_run:
            question.options = question.options[:4]
        fixed += 1

    if not dry_run:
        await db.commit()
    print(f"done - {fixed} fixed, {skipped} skipped ({'dry run, no changes committed' if dry_run else 'committed'})")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="print what would change without committing")
    args = parser.parse_args()
    asyncio.run(main(args.dry_run))
