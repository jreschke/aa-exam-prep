"""
backfill_categories.backfill - only categories below the min-existing
threshold get topped up; already-populated ones are left alone so it's
safe to re-run after a manual generate_batch.py top-up.

Requires a live Postgres instance (DATABASE_URL) - skips cleanly without one.
"""
import os
import uuid

import pytest

import scripts.backfill_categories as backfill_categories
from app.models.orm import Question, TaxonomyCategory

pytestmark = pytest.mark.skipif(
    "DATABASE_URL" not in os.environ,
    reason="requires a live Postgres instance",
)


def _question(category_id):
    return Question(
        stem="Sample stem?",
        options=[{"id": "a", "text": "A", "is_correct": True}, {"id": "b", "text": "B", "is_correct": False}],
        explanation="Because.",
        citation={"source_resource_id": str(uuid.uuid4()), "locator": "slide 1"},
        taxonomy_category_id=category_id,
        status="warned",
        generation_metadata={"model": "test", "model_version": "1", "prompt_template_id": "tpl-1"},
    )


@pytest.mark.asyncio
async def test_backfill_skips_populated_and_generates_for_empty(db_session, monkeypatch):
    # backfill() opens its own connection via get_db() (same pattern as
    # generate_batch.run_batch) rather than taking an injected session -
    # committing through db_session here is enough, since both point at
    # the same DATABASE_URL and Postgres commits are cross-connection visible.
    parent = TaxonomyCategory(name=f"Backfill Parent {uuid.uuid4()}", version=1)
    db_session.add(parent)
    await db_session.flush()

    populated = TaxonomyCategory(name=f"Backfill Populated {uuid.uuid4()}", parent_id=parent.id, version=1)
    empty = TaxonomyCategory(name=f"Backfill Empty {uuid.uuid4()}", parent_id=parent.id, version=1)
    db_session.add(populated)
    db_session.add(empty)
    await db_session.flush()
    db_session.add(_question(populated.id))
    await db_session.commit()

    calls = []

    async def _fake_run_batch(category_id, category_name, count):
        calls.append((category_id, category_name, count))

    monkeypatch.setattr(backfill_categories, "run_batch", _fake_run_batch)

    await backfill_categories.backfill(count=5, min_existing=1)

    called_ids = {c[0] for c in calls}
    assert empty.id in called_ids
    assert populated.id not in called_ids
