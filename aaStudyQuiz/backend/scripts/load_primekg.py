"""
Loads PrimeKG's kg.csv into the flattened primekg_node / primekg_edge
tables (migrations/008_primekg.sql).

DOWNLOAD FIRST (I can't fetch this myself - dataverse.harvard.edu is
outside my network access):
    wget -O kg.csv https://dataverse.harvard.edu/api/access/datafile/6180620

SIZE WARNING: the full PrimeKG dataset (~8.1M edges, ~130K nodes) will
likely exceed Supabase's 500MB free-tier database cap. By default this
script filters to CLINICAL_NODE_TYPES (drug, disease, effect/phenotype,
anatomy, exposure) - the molecular-biology types (gene/protein,
biological_process, molecular_function, cellular_component, pathway) that
make up most of the full dataset aren't relevant to an AA certification
exam anyway. Pass --node-types all to disable filtering and load
everything (only if you have headroom for it, e.g. a paid tier or local
Postgres).

The file is large even after filtering (several hundred MB unfiltered).
This script streams it with the stdlib csv module (never loads the whole
file into memory) and uses asyncpg's COPY for bulk insert, which is
dramatically faster than row-by-row INSERTs at this scale.

USAGE:
    python -m scripts.load_primekg --csv-path ./kg.csv
    python -m scripts.load_primekg --csv-path ./kg.csv --node-types drug,disease
    python -m scripts.load_primekg --csv-path ./kg.csv --node-types all

Expected columns in kg.csv (confirmed against PrimeKG's own README/loading
examples): relation, display_relation, x_index, x_id, x_type, x_name,
x_source, y_index, y_id, y_type, y_name, y_source.
"""
import argparse
import asyncio
import csv
import sys

import asyncpg

from app.config import settings

NODE_BATCH_SIZE = 20_000
EDGE_BATCH_SIZE = 20_000

REQUIRED_COLUMNS = {
    "relation", "display_relation",
    "x_index", "x_id", "x_type", "x_name", "x_source",
    "y_index", "y_id", "y_type", "y_name", "y_source",
}

# PrimeKG's full node-type list (from the PrimeKG paper): gene/protein,
# drug, effect/phenotype, disease, biological_process, molecular_function,
# cellular_component, exposure, pathway, anatomy. The molecular-biology
# types (gene/protein, biological_process, molecular_function,
# cellular_component, pathway) make up the large majority of the ~8.1M
# edges and aren't relevant to an AA certification exam - they're also
# almost certainly why a full load blows past Supabase's 500MB free-tier
# cap. This default keeps only the clinically-relevant types.
CLINICAL_NODE_TYPES = {"drug", "disease", "effect/phenotype", "anatomy", "exposure"}


def edge_passes_filter(x_type: str, y_type: str, keep_types: set[str] | None) -> bool:
    """
    An edge is kept only if BOTH endpoints are in `keep_types` - this is
    deliberately strict (not "either endpoint") so the loaded graph stays
    entirely within the clinically-relevant subset rather than pulling in,
    e.g., a gene/protein node just because it's attached to one kept drug.
    `keep_types=None` disables filtering entirely (loads everything).
    """
    if keep_types is None:
        return True
    return x_type in keep_types and y_type in keep_types


def _normalized_dsn() -> str:
    # asyncpg's raw connect() wants a plain postgresql:// DSN, not the
    # +asyncpg SQLAlchemy driver suffix used elsewhere in this project.
    url = settings.database_url
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


async def load(csv_path: str, keep_types: set[str] | None) -> None:
    conn = await asyncpg.connect(_normalized_dsn(), statement_cache_size=0)
    try:
        await _load_nodes_and_edges(conn, csv_path, keep_types=keep_types)
    finally:
        await conn.close()


async def _load_nodes_and_edges(
    conn: asyncpg.Connection, csv_path: str, keep_types: set[str] | None = None
) -> None:
    seen_node_indices: set[int] = set()
    node_batch: list[tuple] = []
    edge_batch: list[tuple] = []
    total_nodes = 0
    total_edges = 0
    total_skipped = 0

    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        missing = REQUIRED_COLUMNS - set(reader.fieldnames or [])
        if missing:
            print(f"ERROR: kg.csv is missing expected columns: {missing}", file=sys.stderr)
            print(f"Found columns: {reader.fieldnames}", file=sys.stderr)
            sys.exit(1)

        for row_num, row in enumerate(reader, start=1):
            if not edge_passes_filter(row["x_type"], row["y_type"], keep_types):
                total_skipped += 1
                continue

            for prefix in ("x", "y"):
                index = int(row[f"{prefix}_index"])
                if index not in seen_node_indices:
                    seen_node_indices.add(index)
                    node_batch.append(
                        (index, row[f"{prefix}_id"], row[f"{prefix}_type"], row[f"{prefix}_name"], row[f"{prefix}_source"])
                    )

            edge_batch.append(
                (row["relation"], row["display_relation"], int(row["x_index"]), int(row["y_index"]))
            )

            if len(node_batch) >= NODE_BATCH_SIZE:
                total_nodes += await _flush_nodes(conn, node_batch)
                node_batch = []
            if len(edge_batch) >= EDGE_BATCH_SIZE:
                # CRITICAL: flush any pending nodes first, even if node_batch
                # hasn't hit its own threshold. Edges vastly outnumber
                # distinct nodes, so edge_batch reliably fills up faster -
                # without this, an edge can reference a node that's still
                # sitting unflushed in node_batch, violating the FK
                # constraint on primekg_edge.x_index/y_index.
                if node_batch:
                    total_nodes += await _flush_nodes(conn, node_batch)
                    node_batch = []
                total_edges += await _flush_edges(conn, edge_batch)
                edge_batch = []

            if row_num % 500_000 == 0:
                print(f"...processed {row_num} rows ({total_nodes} nodes, {total_edges} edges, {total_skipped} filtered out so far)")

        if node_batch:
            total_nodes += await _flush_nodes(conn, node_batch)
        if edge_batch:
            total_edges += await _flush_edges(conn, edge_batch)

    print(f"done: loaded {total_nodes} nodes and {total_edges} edges ({total_skipped} rows filtered out)")


async def _flush_nodes(conn: asyncpg.Connection, batch: list[tuple]) -> int:
    # ON CONFLICT DO NOTHING via a temp staging approach isn't available
    # through copy_records_to_table directly, so nodes use executemany with
    # an upsert - node volume (~130K) is small enough that this is fine;
    # it's the edge volume (~8M) where COPY's speed actually matters.
    await conn.executemany(
        """
        INSERT INTO primekg_node (node_index, node_id, node_type, node_name, node_source)
        VALUES ($1, $2, $3, $4, $5)
        ON CONFLICT (node_index) DO NOTHING
        """,
        batch,
    )
    return len(batch)


async def _flush_edges(conn: asyncpg.Connection, batch: list[tuple]) -> int:
    await conn.copy_records_to_table(
        "primekg_edge",
        records=batch,
        columns=["relation", "display_relation", "x_index", "y_index"],
    )
    return len(batch)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv-path", required=True, help="path to a downloaded kg.csv")
    parser.add_argument(
        "--node-types",
        default=",".join(sorted(CLINICAL_NODE_TYPES)),
        help=(
            "Comma-separated node types to keep (edge kept only if BOTH "
            "endpoints match). Default is the clinically-relevant subset "
            f"({', '.join(sorted(CLINICAL_NODE_TYPES))}) - this is what "
            "keeps the load small enough for a free-tier Postgres. Pass "
            "'all' to disable filtering and load the entire dataset "
            "(~8.1M edges, likely exceeds a 500MB free-tier database)."
        ),
    )
    args = parser.parse_args()

    keep_types = None if args.node_types.strip().lower() == "all" else set(args.node_types.split(","))

    asyncio.run(load(args.csv_path, keep_types=keep_types))


if __name__ == "__main__":
    main()
