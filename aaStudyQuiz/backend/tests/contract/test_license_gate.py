"""
T015 (Constitution VII / FR-018): a source_resource cannot be activated for
ingestion while license_status is unresolved. Enforced by the trg_license_gate
trigger in migrations/001_source_resource.sql. Requires a live Postgres
instance with migrations 001-006 already applied - skips cleanly without one.
"""
import os

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

pytestmark = pytest.mark.skipif(
    "DATABASE_URL" not in os.environ,
    reason="requires a live Postgres instance with migrations 001-006 applied",
)


@pytest.mark.asyncio
async def test_activating_resource_with_unresolved_license_raises(db_session):
    with pytest.raises(DBAPIError, match="license_status"):
        await db_session.execute(
            text(
                """
                INSERT INTO source_resource (name, resource_type, license_status, is_active)
                VALUES (:name, 'slide_deck', 'unresolved', true)
                """
            ),
            {"name": "Test Deck - should be rejected"},
        )


@pytest.mark.asyncio
async def test_activating_resource_with_cleared_license_succeeds(db_session):
    result = await db_session.execute(
        text(
            """
            INSERT INTO source_resource (name, resource_type, license_status, is_active)
            VALUES (:name, 'slide_deck', 'cleared', true)
            RETURNING id
            """
        ),
        {"name": "Test Deck - should be accepted"},
    )
    row = result.fetchone()
    assert row is not None
