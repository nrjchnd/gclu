"""Prove runtime evaluation, separately from syntax acceptance."""
import json
import pytest
from runner import ROOT, load_core_lib, run_golden_conversation


@pytest.mark.parametrize("guard,allowed", [
    ("party_size >= 4 && party_size != 9", True),
    ("party_size >= 9 || party_size == 8", False),
    ("not (party_size < 4 or party_size > 4)", True),
    ("entity_present('reservation_time')", False),
    ("reservation_time != '8'", False),
    ("entity_fresh('party_size')", True),
])
def test_typed_runtime_guard_results(tmp_path, guard, allowed):
    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    edge = next(e for e in graph["edges"] if e["id"] == "e_party_captured")
    edge["guards"] = [guard]
    path = tmp_path / "guard.json"
    path.write_text(json.dumps(graph))
    result = run_golden_conversation(load_core_lib(), {
        "fixture_id": "guard-evaluation", "graph_file": str(path),
        "tenant_id": graph["tenant_id"], "graph_id": graph["graph_id"],
        "turns": [
            {"kind": "speech", "input": "book", "expect_node": "n_collect_party_size", "expect_outcome": "continue"},
            {"kind": "speech", "input": "four", "expect_node": "n_collect_time" if allowed else "n_collect_party_size",
             "expect_outcome": "continue", "expect_entities": {"party_size": "4" if allowed else None}},
        ],
    })
    assert result.passed, result.details
