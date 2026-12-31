"""
Loads PrimeKG's kg.csv into a local SQLite file (app/models/primekg_orm.py)
instead of Postgres - see app/config.py's primekg_sqlite_path docstring for
why this is now the default path. Reuses the filtering logic from
scripts/load_primekg.py (the Postgres version, kept for anyone later
moving to a paid Postgres tier).

DOWNLOAD FIRST (I can't fetch this myself - dataverse.harvard.edu is
outside my network access):
    wget -O kg.csv https://dataverse.harvard.edu/api/access/datafile/6180620

Unlike the Postgres loader, there's no free-tier size concern here - it's
your local disk. The clinical-node-type filter is still applied by default
though, since the molecular-biology types aren't relevant to an AA exam
regardless of storage location; pass --node-types all if you want the full
graph.

USAGE:
    python -m scripts.load_primekg_sqlite --csv-path ./kg.csv
    python -m scripts.load_primekg_sqlite --csv-path ./kg.csv --node-types all
"""
import argparse
import csv
import sqlite3
import sys

from app.config import settings
from scripts.load_primekg import CLINICAL_NODE_TYPES, REQUIRED_COLUMNS, edge_passes_filter

BATCH_SIZE = 20_000


def load(csv_path: str, sqlite_path: str, keep_types: set[str] | None) -> None:
    conn = sqlite3.connect(sqlite_path)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        _create_schema(conn)
        _load_nodes_and_edges(conn, csv_path, keep_types)
        _populate_fts(conn)
        conn.commit()
    finally:
        conn.close()


def _create_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS primekg_node (
            node_index INTEGER PRIMARY KEY,
            node_id TEXT NOT NULL,
            node_type TEXT NOT NULL,
            node_name TEXT NOT NULL,
            node_source TEXT
        );
        CREATE TABLE IF NOT EXISTS primekg_edge (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            relation TEXT NOT NULL,
            display_relation TEXT,
            x_index INTEGER NOT NULL REFERENCES primekg_node(node_index),
            y_index INTEGER NOT NULL REFERENCES primekg_node(node_index)
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS primekg_node_fts
            USING fts5(node_name, content='primekg_node', content_rowid='node_index');
        """
    )


def _load_nodes_and_edges(conn: sqlite3.Connection, csv_path: str, keep_types: set[str] | None) -> None:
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

            if len(node_batch) >= BATCH_SIZE:
                total_nodes += _flush_nodes(conn, node_batch)
                node_batch = []
            if len(edge_batch) >= BATCH_SIZE:
                # Same ordering fix as the Postgres loader: flush pending
                # nodes before edges, since edges accumulate faster.
                if node_batch:
                    total_nodes += _flush_nodes(conn, node_batch)
                    node_batch = []
                total_edges += _flush_edges(conn, edge_batch)
                edge_batch = []

            if row_num % 500_000 == 0:
                print(f"...processed {row_num} rows ({total_nodes} nodes, {total_edges} edges, {total_skipped} filtered out so far)")

        if node_batch:
            total_nodes += _flush_nodes(conn, node_batch)
        if edge_batch:
            total_edges += _flush_edges(conn, edge_batch)

    print(f"done: loaded {total_nodes} nodes and {total_edges} edges ({total_skipped} rows filtered out)")


def _flush_nodes(conn: sqlite3.Connection, batch: list[tuple]) -> int:
    conn.executemany(
        "INSERT OR IGNORE INTO primekg_node (node_index, node_id, node_type, node_name, node_source) VALUES (?, ?, ?, ?, ?)",
        batch,
    )
    return len(batch)


def _flush_edges(conn: sqlite3.Connection, batch: list[tuple]) -> int:
    conn.executemany(
        "INSERT INTO primekg_edge (relation, display_relation, x_index, y_index) VALUES (?, ?, ?, ?)",
        batch,
    )
    return len(batch)


def _populate_fts(conn: sqlite3.Connection) -> None:
    print("populating full-text search index...")
    conn.execute("INSERT INTO primekg_node_fts(rowid, node_name) SELECT node_index, node_name FROM primekg_node")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv-path", required=True, help="path to a downloaded kg.csv")
    parser.add_argument("--sqlite-path", default=None, help="defaults to settings.primekg_sqlite_path")
    parser.add_argument(
        "--node-types",
        default=",".join(sorted(CLINICAL_NODE_TYPES)),
        help="comma-separated node types to keep, or 'all' to disable filtering",
    )
    args = parser.parse_args()

    keep_types = None if args.node_types.strip().lower() == "all" else set(args.node_types.split(","))
    sqlite_path = args.sqlite_path or settings.primekg_sqlite_path

    load(args.csv_path, sqlite_path, keep_types)


if __name__ == "__main__":
    main()
