"""
End-to-end test for scripts.load_primekg_sqlite: writes a small synthetic
CSV, loads it into a real (temp file) SQLite database, then queries it
back - including the FTS5 index - to confirm the whole pipeline actually
works, not just that individual functions don't error.
"""
import csv
import sqlite3

from scripts.load_primekg_sqlite import load

FIELDNAMES = [
    "relation", "display_relation",
    "x_index", "x_id", "x_type", "x_name", "x_source",
    "y_index", "y_id", "y_type", "y_name", "y_source",
]


def _write_fake_kg_csv(path, rows: list[dict]) -> None:
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)


def test_load_and_query_end_to_end(tmp_path):
    rows = [
        {
            "relation": "drug_disease", "display_relation": "treats",
            "x_index": "1", "x_id": "D001", "x_type": "drug", "x_name": "Propofol", "x_source": "DrugBank",
            "y_index": "2", "y_id": "C001", "y_type": "disease", "y_name": "Anesthesia induction", "y_source": "MONDO",
        },
        {
            # This row should be filtered out by the default clinical-types
            # filter (gene/protein isn't in CLINICAL_NODE_TYPES)
            "relation": "drug_gene", "display_relation": "target",
            "x_index": "1", "x_id": "D001", "x_type": "drug", "x_name": "Propofol", "x_source": "DrugBank",
            "y_index": "99", "y_id": "G001", "y_type": "gene/protein", "y_name": "GABRA1", "y_source": "NCBI",
        },
    ]
    csv_path = tmp_path / "fake_kg.csv"
    _write_fake_kg_csv(csv_path, rows)
    sqlite_path = tmp_path / "test_primekg_filtered.db"

    from scripts.load_primekg import CLINICAL_NODE_TYPES
    load(str(csv_path), str(sqlite_path), keep_types=CLINICAL_NODE_TYPES)

    conn = sqlite3.connect(str(sqlite_path))
    try:
        nodes = conn.execute("SELECT node_index, node_name, node_type FROM primekg_node").fetchall()
        edges = conn.execute("SELECT x_index, y_index FROM primekg_edge").fetchall()

        # Only the drug/disease edge should have made it through the filter
        assert len(edges) == 1
        node_types = {n[2] for n in nodes}
        assert "gene/protein" not in node_types  # filtered out
        assert "drug" in node_types
        assert "disease" in node_types

        # FTS5 index should be queryable
        fts_result = conn.execute(
            "SELECT rowid FROM primekg_node_fts WHERE primekg_node_fts MATCH 'Propofol'"
        ).fetchall()
        assert len(fts_result) == 1
        assert fts_result[0][0] == 1  # Propofol's node_index
    finally:
        conn.close()
