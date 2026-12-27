import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from runner import ROOT, load_core_lib, run_golden_conversation


def test_enum_matches_only_complete_phrase(tmp_path):
    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    graph["entities"]["party_size"] = {"type": "enum", "values": ["small group"]}
    path = tmp_path / "phrase.gclu.json"
    path.write_text(json.dumps(graph))
    result = run_golden_conversation(load_core_lib(), {
        "fixture_id": "enum-boundaries",
        "tenant_id": graph["tenant_id"],
        "graph_id": graph["graph_id"],
        "graph_file": str(path),
        "turns": [
            {"kind": "speech", "input": text, "expect_node": node,
             "expect_outcome": "continue", "expect_entities": {"party_size": value}}
            for text, node, value in [
                ("book", "n_collect_party_size", None),
                ("small groups", "n_collect_party_size", None),
                ("a small group, please", "n_collect_time", "small group"),
            ]
        ],
    })
    assert result.passed, result.details
