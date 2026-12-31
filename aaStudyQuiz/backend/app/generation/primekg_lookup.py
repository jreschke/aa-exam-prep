"""
PrimeKG fact-lookup interface (T030). PrimeKG lives in a local SQLite
store (app/models/primekg_orm.py, app/primekg_db.py) rather than Postgres -
see app/config.py's primekg_sqlite_path docstring for why. This function
takes two sessions: `db` (Postgres) only to resolve the taxonomy
category's name, and `primekg_db` (SQLite) for the actual node/edge
queries via FTS5 full-text search.
"""
import re
import uuid
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.orm import TaxonomyCategory
from app.models.primekg_orm import PrimeKGEdge, PrimeKGNode

# FTS5's MATCH query has its own syntax (&, ", (, ), *, : are all operators/
# reserved) - a category name like "Neurologic & Neuromuscular" or
# "Otolaryngology, Plastic Surgery, & Ophthalmology" fed to it raw raises a
# sqlite3.OperationalError instead of just matching, which would crash the
# whole batch run. Category names are never meant as structured queries, so
# strip anything that isn't a word character before matching.
_FTS5_UNSAFE_CHARS = re.compile(r"[^\w\s]")


def _sanitize_fts5_query(raw: str) -> str:
    """
    OR the remaining words together rather than FTS5's default implicit
    AND - each FTS row is a single PrimeKG node's (short, specific) name,
    so a multi-word category like "Neurologic & Neuromuscular" should
    match a node named either, not require one improbable node whose name
    contains every word in the category.
    """
    tokens = _FTS5_UNSAFE_CHARS.sub(" ", raw).split()
    return " OR ".join(tokens)


@dataclass
class PrimeKGFact:
    node_id: str
    edge_id: str | None
    description: str  # human-readable fact text, e.g. "Drug X treats Condition Y"


class PrimeKGLookupFn(Protocol):
    async def __call__(
        self, db: AsyncSession, primekg_db: AsyncSession, taxonomy_category_id: uuid.UUID, top_k: int = 5
    ) -> list[PrimeKGFact]: ...


async def lookup_primekg_facts(
    db: AsyncSession,
    primekg_db: AsyncSession,
    taxonomy_category_id: uuid.UUID,
    top_k: int = 5,
    query_override: str | None = None,
) -> list[PrimeKGFact]:
    """
    FTS5-searches primekg_node_fts for the taxonomy category's name (or
    `query_override`), then returns edges touching the matched nodes as
    human-readable facts.
    """
    if query_override:
        query_text = query_override
    else:
        category = await db.get(TaxonomyCategory, taxonomy_category_id)
        if category is None:
            raise ValueError(f"no taxonomy_category with id {taxonomy_category_id}")
        query_text = category.name

    matched_indices = (
        await primekg_db.execute(
            text("SELECT rowid FROM primekg_node_fts WHERE primekg_node_fts MATCH :q LIMIT :top_k"),
            {"q": _sanitize_fts5_query(query_text), "top_k": top_k},
        )
    ).scalars().all()

    if not matched_indices:
        return []

    edges = (
        await primekg_db.execute(
            select(PrimeKGEdge)
            .where(PrimeKGEdge.x_index.in_(matched_indices) | PrimeKGEdge.y_index.in_(matched_indices))
            .limit(top_k)
        )
    ).scalars().all()

    if not edges:
        return []

    # Fetch names for EVERY node these edges reference - not just the
    # FTS-matched ones, since a fact's other endpoint (e.g. "Anesthesia
    # induction" when the match was on "Propofol") is just as necessary
    # for a readable description.
    all_referenced_indices = {e.x_index for e in edges} | {e.y_index for e in edges}
    referenced_nodes = (
        await primekg_db.execute(select(PrimeKGNode).where(PrimeKGNode.node_index.in_(all_referenced_indices)))
    ).scalars().all()
    node_by_index = {n.node_index: n for n in referenced_nodes}

    facts: list[PrimeKGFact] = []
    for edge in edges:
        x_node = node_by_index.get(edge.x_index)
        y_node = node_by_index.get(edge.y_index)
        x_name = x_node.node_name if x_node else f"node#{edge.x_index}"
        y_name = y_node.node_name if y_node else f"node#{edge.y_index}"
        facts.append(
            PrimeKGFact(
                node_id=str(edge.x_index),
                edge_id=str(edge.id),
                description=f"{x_name} --[{edge.display_relation or edge.relation}]--> {y_name}",
            )
        )

    return facts
