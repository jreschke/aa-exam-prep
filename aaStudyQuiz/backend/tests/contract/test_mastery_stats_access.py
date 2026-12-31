"""
T024 (NFR-003): a user can view and reset their own long-term mastery
stats. Exercises the repository layer (backend/app/mastery/repository.py,
T049/T053) directly against a live Postgres instance - the FastAPI route
layer (backend/app/mastery/routes.py) is a thin self-only guard on top of
these same functions (see test_mastery_routes_require_self below, which
needs no DB). Skipped without DATABASE_URL.
"""
import os
import uuid

import pytest
from fastapi import HTTPException

from app.mastery.repository import delete_for_user, get_or_create_record, list_for_user
from app.mastery.routes import _require_self
from app.models.orm import TaxonomyCategory

pytestmark = pytest.mark.skipif(
    "DATABASE_URL" not in os.environ,
    reason="requires a live Postgres instance and app.mastery routes (T053)",
)


async def _make_sub_category(db_session) -> TaxonomyCategory:
    category = TaxonomyCategory(name=f"Test Sub-Category {uuid.uuid4()}", version=1)
    db_session.add(category)
    await db_session.commit()
    await db_session.refresh(category)
    return category


@pytest.mark.asyncio
async def test_get_mastery_returns_users_own_records_only(db_session):
    category = await _make_sub_category(db_session)
    user_a = str(uuid.uuid4())
    user_b = str(uuid.uuid4())

    await get_or_create_record(db_session, user_id=user_a, sub_category_id=category.id)
    await get_or_create_record(db_session, user_id=user_b, sub_category_id=category.id)

    records_a = await list_for_user(db_session, user_a)
    records_b = await list_for_user(db_session, user_b)

    assert {str(r.sub_category_id) for r in records_a} == {str(category.id)}
    assert all(str(r.user_id) == user_a for r in records_a)
    assert all(str(r.user_id) == user_b for r in records_b)


@pytest.mark.asyncio
async def test_delete_mastery_resets_records(db_session):
    category = await _make_sub_category(db_session)
    user_a = str(uuid.uuid4())
    user_b = str(uuid.uuid4())

    await get_or_create_record(db_session, user_id=user_a, sub_category_id=category.id)
    await get_or_create_record(db_session, user_id=user_b, sub_category_id=category.id)

    deleted_count = await delete_for_user(db_session, user_a)

    assert deleted_count == 1
    assert await list_for_user(db_session, user_a) == []
    assert len(await list_for_user(db_session, user_b)) == 1


def test_mastery_routes_require_self():
    _require_self("user-1", "user-1")  # no raise

    with pytest.raises(HTTPException) as exc_info:
        _require_self("user-1", "user-2")
    assert exc_info.value.status_code == 403
