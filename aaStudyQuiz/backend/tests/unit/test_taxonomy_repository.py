"""
T036: taxonomy repository. Constitution IV requires the taxonomy to be
versioned - this tests that renaming a category bumps its version rather
than silently overwriting it, so category-tag references elsewhere stay
auditable against which taxonomy version they were tagged under.
"""
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.taxonomy.repository import create_category, rename_category


@pytest.mark.asyncio
async def test_create_category_starts_at_version_1():
    db = MagicMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()

    await create_category(db, name="Pharmacology")

    stored = db.add.call_args.args[0]
    assert stored.name == "Pharmacology"
    assert stored.version == 1
    assert stored.parent_id is None


@pytest.mark.asyncio
async def test_create_subcategory_links_parent():
    db = MagicMock()
    db.add = MagicMock()
    db.commit = AsyncMock()
    db.refresh = AsyncMock()

    await create_category(db, name="Induction Agents", parent_id="parent-uuid")

    stored = db.add.call_args.args[0]
    assert stored.parent_id == "parent-uuid"


@pytest.mark.asyncio
async def test_rename_bumps_version():
    db = MagicMock()
    existing = MagicMock(name="existing", version=1, name_value="Old Name")
    existing.name = "Old Name"
    existing.version = 1
    db.get = AsyncMock(return_value=existing)
    db.commit = AsyncMock()
    db.refresh = AsyncMock()

    updated = await rename_category(db, category_id="cat-1", new_name="New Name")

    assert updated.name == "New Name"
    assert updated.version == 2


@pytest.mark.asyncio
async def test_rename_to_same_name_does_not_bump_version():
    db = MagicMock()
    existing = MagicMock()
    existing.name = "Pharmacology"
    existing.version = 1
    db.get = AsyncMock(return_value=existing)
    db.commit = AsyncMock()
    db.refresh = AsyncMock()

    updated = await rename_category(db, category_id="cat-1", new_name="Pharmacology")

    assert updated.version == 1  # no-op rename shouldn't churn the version
