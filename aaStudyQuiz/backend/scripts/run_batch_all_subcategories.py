"""
One-off: runs generate_batch.py --count 20 for every taxonomy sub-category
(parent_id IS NOT NULL, same filter app/quiz/routes.py's comprehensive
mode uses), now that the shared DB's chunks are grounded in MedEmbed-large
embeddings. Subprocess per category - isolates DB sessions and lets one
category's failure/hang not take down the whole run, same pattern as
earlier ad-hoc "run all categories" drivers this session.

USAGE:
    python -m scripts.run_batch_all_subcategories
"""
import asyncio
import subprocess
import sys

from sqlalchemy import select

from app.db import get_db
from app.models.orm import TaxonomyCategory


async def get_subcategories() -> list[tuple[str, str]]:
    db_gen = get_db()
    db = await anext(db_gen)
    result = await db.execute(
        select(TaxonomyCategory).where(TaxonomyCategory.parent_id.is_not(None)).order_by(TaxonomyCategory.name)
    )
    return [(str(c.id), c.name) for c in result.scalars().all()]


def main() -> None:
    categories = asyncio.run(get_subcategories())
    total = len(categories)
    print(f"Running generate_batch --count 20 for {total} sub-categories...")

    for i, (cat_id, cat_name) in enumerate(categories, 1):
        print(f"===== [{i}/{total}] {cat_name} ({cat_id}) =====", flush=True)
        subprocess.run(
            [sys.executable, "-m", "scripts.generate_batch",
             "--category-id", cat_id, "--category-name", cat_name, "--count", "20"],
        )
        print(f"----- [{i}/{total}] done: {cat_name} -----", flush=True)

    print("ALL DONE")


if __name__ == "__main__":
    main()
