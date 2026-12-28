"""Tests for tenant-scoped prediction indexes, score validation, OOD floor, and deadline (G01-G08)."""
import json
from pathlib import Path
from gclu_jepa.indexer import embed_text
from gclu_jepa.predictor import JepaPredictor


def test_tenant_scoped_indexes_prevent_cross_tenant_leakage_g02_g03(tmp_path: Path):
    idx_a = {
        "tenant_id": "tenant-a",
        "graph_id": "shared-graph",
        "revision": "1",
        "dim": 128,
        "targets": {"n_alpha": embed_text("book a table", 128)},
    }
    idx_b = {
        "tenant_id": "tenant-b",
        "graph_id": "shared-graph",
        "revision": "1",
        "dim": 128,
        "targets": {"n_beta": embed_text("check order status", 128)},
    }
    pa = tmp_path / "a.idx.json"
    pb = tmp_path / "b.idx.json"
    pa.write_text(json.dumps(idx_a), encoding="utf-8")
    pb.write_text(json.dumps(idx_b), encoding="utf-8")

    pred = JepaPredictor()
    pred.load_index(pa)
    pred.load_index(pb)

    # Tenant A cannot see Tenant B's target
    assert pred.predict("shared-graph", "check order status", ["n_beta"], tenant_id="tenant-a", revision="1") == []
    # Tenant A sees its own target, deduplicating repeated candidate IDs
    res = pred.predict("shared-graph", "book a table", ["n_alpha", "n_alpha"], tenant_id="tenant-a", revision="1")
    assert len(res) == 1 and res[0].node_id == "n_alpha" and res[0].confidence == 1.0
    # Unrelated OOD utterance returns empty
    assert pred.predict("shared-graph", "quantum entanglement", ["n_alpha"], tenant_id="tenant-a", revision="1") == []
