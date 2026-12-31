"""
Tests scripts.load_primekg's parsing/dedup logic against a small synthetic
CSV shaped like a slice of the real kg.csv - not the actual ~8M-row
PrimeKG file (which requires downloading from Harvard Dataverse, outside
this environment's network access).
"""
import csv
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from scripts.load_primekg import _load_nodes_and_edges

FIELDNAMES = [
    "relation", "display_relation",
    "x_index", "x_id", "x_type", "x_name", "x_source",
    "y_index", "y_id", "y_type", "y_name", "y_source",
]


def _write_fake_kg_csv(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)


@pytest.mark.asyncio
async def test_dedups_nodes_shared_across_edges(tmp_path):
    # Two edges sharing the same x-node - should only insert that node once
    rows = [
        {
            "relation": "drug_disease", "display_relation": "treats",
            "x_index": "1", "x_id": "D001", "x_type": "drug", "x_name": "Propofol", "x_source": "DrugBank",
            "y_index": "2", "y_id": "C001", "y_type": "disease", "y_name": "Anesthesia induction", "y_source": "MONDO",
        },
        {
            "relation": "drug_disease", "display_relation": "contraindicated_in",
            "x_index": "1", "x_id": "D001", "x_type": "drug", "x_name": "Propofol", "x_source": "DrugBank",
            "y_index": "3", "y_id": "C002", "y_type": "disease", "y_name": "Egg allergy", "y_source": "MONDO",
        },
    ]
    csv_path = tmp_path / "fake_kg.csv"
    _write_fake_kg_csv(csv_path, rows)

    conn = MagicMock()
    conn.executemany = AsyncMock()
    conn.copy_records_to_table = AsyncMock()

    await _load_nodes_and_edges(conn, str(csv_path))

    # 3 distinct nodes (index 1, 2, 3) despite node 1 appearing in both edges
    node_batch_arg = conn.executemany.call_args.args[1]
    assert len(node_batch_arg) == 3
    node_indices = {row[0] for row in node_batch_arg}
    assert node_indices == {1, 2, 3}

    # 2 edges, both flushed
    edge_call = conn.copy_records_to_table.call_args
    assert len(edge_call.kwargs["records"]) == 2


@pytest.mark.asyncio
async def test_missing_columns_exits_with_clear_error(tmp_path, capsys):
    # Write a CSV missing the y_source column
    bad_fieldnames = [f for f in FIELDNAMES if f != "y_source"]
    csv_path = tmp_path / "bad_kg.csv"
    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=bad_fieldnames)
        writer.writeheader()

    conn = MagicMock()
    conn.executemany = AsyncMock()
    conn.copy_records_to_table = AsyncMock()

    with pytest.raises(SystemExit):
        await _load_nodes_and_edges(conn, str(csv_path))

    captured = capsys.readouterr()
    assert "y_source" in captured.err


@pytest.mark.asyncio
async def test_nodes_always_flushed_before_edges_that_reference_them(tmp_path, monkeypatch):
    # Regression test: with real PrimeKG volume, edges vastly outnumber
    # distinct nodes, so an edge-batch flush can fire before the
    # node-batch flush - which would violate the FK constraint on
    # primekg_edge.x_index/y_index if nodes aren't flushed first. Force
    # tiny batch sizes here to make that interleaving actually happen with
    # a small, fast test file instead of needing the real ~8M-row CSV.
    import scripts.load_primekg as load_primekg_module

    monkeypatch.setattr(load_primekg_module, "NODE_BATCH_SIZE", 3)
    monkeypatch.setattr(load_primekg_module, "EDGE_BATCH_SIZE", 3)

    # 10 edges, each introducing one brand-new x-node so node_batch grows
    # at the same rate as edge_batch here (worst case for this test) -
    # real data has an even higher edge:node ratio, making the bug worse,
    # not better, so this is a conservative reproduction.
    rows = []
    for i in range(10):
        rows.append(
            {
                "relation": "rel", "display_relation": "rel",
                "x_index": str(i), "x_id": f"D{i}", "x_type": "drug", "x_name": f"Drug{i}", "x_source": "src",
                "y_index": "999", "y_id": "C1", "y_type": "disease", "y_name": "Shared disease", "y_source": "src",
            }
        )
    csv_path = tmp_path / "fake_kg.csv"
    _write_fake_kg_csv(csv_path, rows)

    committed_node_indices: set[int] = set()
    call_order: list[str] = []

    async def fake_executemany(query, batch):
        call_order.append("nodes")
        for row in batch:
            committed_node_indices.add(row[0])

    async def fake_copy_records_to_table(table, records, columns):
        call_order.append("edges")
        # At the moment edges are flushed, every node those edges reference
        # (x_index, y_index) MUST already be in committed_node_indices.
        for record in records:
            x_index, y_index = record[2], record[3]
            assert x_index in committed_node_indices, (
                f"edge referenced x_index={x_index} before its node was flushed"
            )
            assert y_index in committed_node_indices, (
                f"edge referenced y_index={y_index} before its node was flushed"
            )

    conn = MagicMock()
    conn.executemany = AsyncMock(side_effect=fake_executemany)
    conn.copy_records_to_table = AsyncMock(side_effect=fake_copy_records_to_table)

    await _load_nodes_and_edges(conn, str(csv_path))

    assert "edges" in call_order  # confirms the edge path was actually exercised
