"""
T030 rewrite: primekg_lookup now queries a local SQLite store instead of
Postgres. Since SQLite is embedded, this is a genuine integration test
against a real (temporary) database file, not a mock - much higher
confidence than the DB-dependent tests elsewhere in this suite that need
live Supabase. Only the taxonomy category name lookup (still in Postgres)
is mocked here.
"""
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.generation.primekg_lookup import lookup_primekg_facts
from app.models.primekg_orm import PrimeKGEdge, PrimeKGNode, PrimeKGSQLiteBase


@pytest.fixture
async def primekg_sqlite_session(tmp_path):
    db_path = tmp_path / "test_primekg.db"
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}")

    async with engine.begin() as conn:
        await conn.run_sync(PrimeKGSQLiteBase.metadata.create_all)
        # FTS5 virtual table, mirroring what scripts/load_primekg_sqlite.py sets up
        await conn.execute(
            text("CREATE VIRTUAL TABLE primekg_node_fts USING fts5(node_name, content='primekg_node', content_rowid='node_index')")
        )

    session_maker = async_sessionmaker(engine, expire_on_commit=False)
    async with session_maker() as session:
        session.add_all(
            [
                PrimeKGNode(node_index=1, node_id="D001", node_type="drug", node_name="Propofol", node_source="DrugBank"),
                PrimeKGNode(node_index=2, node_id="C001", node_type="disease", node_name="Anesthesia induction", node_source="MONDO"),
                PrimeKGNode(node_index=3, node_id="C002", node_type="disease", node_name="Malignant hyperthermia", node_source="MONDO"),
            ]
        )
        await session.commit()
        await session.execute(
            text("INSERT INTO primekg_node_fts(rowid, node_name) VALUES (1, 'Propofol'), (2, 'Anesthesia induction'), (3, 'Malignant hyperthermia')")
        )
        session.add(PrimeKGEdge(relation="drug_disease", display_relation="treats", x_index=1, y_index=2))
        session.add(PrimeKGEdge(relation="drug_disease", display_relation="contraindicated_in", x_index=1, y_index=3))
        await session.commit()
        yield session

    await engine.dispose()


def _mock_postgres_db_with_category(category_name: str):
    db = MagicMock()
    category = MagicMock()
    category.name = category_name
    db.get = AsyncMock(return_value=category)
    return db


@pytest.mark.asyncio
async def test_finds_facts_matching_category_name(primekg_sqlite_session):
    db = _mock_postgres_db_with_category("Propofol")

    facts = await lookup_primekg_facts(
        db=db, primekg_db=primekg_sqlite_session, taxonomy_category_id="cat-1", top_k=5
    )

    assert len(facts) >= 1
    descriptions = [f.description for f in facts]
    assert any("Propofol" in d and "Anesthesia induction" in d for d in descriptions)


@pytest.mark.asyncio
async def test_query_override_bypasses_category_lookup(primekg_sqlite_session):
    db = MagicMock()
    db.get = AsyncMock(side_effect=AssertionError("should not query Postgres when query_override is given"))

    facts = await lookup_primekg_facts(
        db=db,
        primekg_db=primekg_sqlite_session,
        taxonomy_category_id="cat-1",
        query_override="Malignant hyperthermia",
    )

    assert len(facts) >= 1
    assert any("Malignant hyperthermia" in f.description for f in facts)


@pytest.mark.asyncio
async def test_no_match_returns_empty_list(primekg_sqlite_session):
    db = _mock_postgres_db_with_category("Nonexistent Topic XYZ")

    facts = await lookup_primekg_facts(
        db=db, primekg_db=primekg_sqlite_session, taxonomy_category_id="cat-1"
    )

    assert facts == []


@pytest.mark.asyncio
async def test_special_characters_in_category_name_do_not_crash_fts5(primekg_sqlite_session):
    # Regression: real taxonomy categories like "Neurologic & Neuromuscular"
    # or "Otolaryngology, Plastic Surgery, & Ophthalmology" fed straight
    # into FTS5's MATCH raised sqlite3.OperationalError ("fts5: syntax
    # error near &") instead of matching, which would have crashed the
    # whole batch generation run for those categories.
    db = _mock_postgres_db_with_category("Propofol & Malignant Hyperthermia (?)")

    facts = await lookup_primekg_facts(
        db=db, primekg_db=primekg_sqlite_session, taxonomy_category_id="cat-1", top_k=5
    )

    assert len(facts) >= 1
