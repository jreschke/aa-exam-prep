"""
repository.used_chunk_keys - the (source_resource_id, locator) pairs a
second scripts/generate_batch.py run excludes so it doesn't re-mine the
same chunks a prior run already turned into questions in this category.

Requires a live Postgres instance (DATABASE_URL) - skips cleanly without one.
"""
import os
import uuid

import pytest

from app.generation.repository import used_chunk_keys
from app.models.orm import Question, TaxonomyCategory

pytestmark = pytest.mark.skipif(
    "DATABASE_URL" not in os.environ,
    reason="requires a live Postgres instance",
)


def _question(category_id, resource_id, locator):
    return Question(
        stem="Sample stem?",
        options=[{"id": "a", "text": "A", "is_correct": True}, {"id": "b", "text": "B", "is_correct": False}],
        explanation="Because.",
        citation={"source_resource_id": str(resource_id), "locator": locator},
        taxonomy_category_id=category_id,
        status="warned",
        generation_metadata={"model": "test", "model_version": "1", "prompt_template_id": "tpl-1"},
    )


@pytest.mark.asyncio
async def test_used_chunk_keys_reflects_existing_questions_citations(db_session):
    category = TaxonomyCategory(name=f"Dedup Test {uuid.uuid4()}", version=1)
    db_session.add(category)
    await db_session.flush()

    resource_a, resource_b = uuid.uuid4(), uuid.uuid4()
    db_session.add(_question(category.id, resource_a, "slide 1"))
    db_session.add(_question(category.id, resource_b, "slide 4"))
    await db_session.commit()

    keys = await used_chunk_keys(db_session, category.id)
    assert keys == {(str(resource_a), "slide 1"), (str(resource_b), "slide 4")}


@pytest.mark.asyncio
async def test_used_chunk_keys_scoped_to_the_given_category(db_session):
    category_a = TaxonomyCategory(name=f"Dedup Test A {uuid.uuid4()}", version=1)
    category_b = TaxonomyCategory(name=f"Dedup Test B {uuid.uuid4()}", version=1)
    db_session.add(category_a)
    db_session.add(category_b)
    await db_session.flush()

    db_session.add(_question(category_a.id, uuid.uuid4(), "slide 1"))
    db_session.add(_question(category_b.id, uuid.uuid4(), "slide 2"))
    await db_session.commit()

    keys = await used_chunk_keys(db_session, category_a.id)
    assert len(keys) == 1


@pytest.mark.asyncio
async def test_used_chunk_keys_empty_for_a_category_with_no_questions(db_session):
    category = TaxonomyCategory(name=f"Dedup Test Empty {uuid.uuid4()}", version=1)
    db_session.add(category)
    await db_session.commit()

    assert await used_chunk_keys(db_session, category.id) == set()
