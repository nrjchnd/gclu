import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from runner import ROOT, load_core_lib, run_golden_conversation


def _graph_file(tmp_path, mutate=None):
    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    if mutate:
        mutate(graph)
    path = tmp_path / "entity-limits.gclu.json"
    path.write_text(json.dumps(graph))
    return graph, path


def _booking_turns(value, kind="speech", expected_party=None):
    return [
        {"kind": "event", "input": "session.start", "expect_node": "n_greet", "expect_outcome": "continue"},
        {"kind": "speech", "input": "book", "expect_node": "n_collect_party_size", "expect_outcome": "continue"},
        {
            "kind": kind,
            "input": value,
            "expect_node": "n_collect_time" if expected_party is not None else "n_collect_party_size",
            "expect_outcome": "continue",
            "expect_entities": {"party_size": expected_party},
        },
    ]


@pytest.mark.parametrize(
    ("kind", "input_value", "expected"),
    [
        ("speech", "two", "2"),
        ("speech", "eight", "8"),
        ("speech", "one", None),
        ("speech", "nine", None),
        ("dtmf", "2", "2"),
        ("dtmf", "8", "8"),
        ("dtmf", "1", None),
        ("dtmf", "9", None),
    ],
)
def test_integer_minimum_and_maximum_apply_to_speech_and_dtmf(tmp_path, kind, input_value, expected):
    def set_limits(graph):
        graph["entities"]["party_size"].update({"minimum": 2, "maximum": 8})

    graph, path = _graph_file(tmp_path, set_limits)
    result = run_golden_conversation(load_core_lib(), {
        "fixture_id": f"entity-limit-{kind}-{input_value}",
        "tenant_id": graph["tenant_id"],
        "graph_id": graph["graph_id"],
        "graph_file": str(path),
        "turns": _booking_turns(input_value, kind, expected),
    })
    assert result.passed, result.details


@pytest.mark.parametrize("invalid_time", ["24:00", "13 pm"])
def test_invalid_clock_values_do_not_capture_reservation_time(tmp_path, invalid_time):
    graph, path = _graph_file(tmp_path)
    turns = [
        {"kind": "event", "input": "session.start", "expect_node": "n_greet", "expect_outcome": "continue"},
        {"kind": "speech", "input": "book", "expect_node": "n_collect_party_size", "expect_outcome": "continue"},
        {"kind": "speech", "input": "eight", "expect_node": "n_collect_time", "expect_outcome": "continue", "expect_entities": {"party_size": "8"}},
        {"kind": "speech", "input": invalid_time, "expect_node": "n_collect_time", "expect_outcome": "continue", "expect_entities": {"reservation_time": None}},
    ]
    result = run_golden_conversation(load_core_lib(), {
        "fixture_id": f"invalid-clock-{invalid_time}",
        "tenant_id": graph["tenant_id"],
        "graph_id": graph["graph_id"],
        "graph_file": str(path),
        "turns": turns,
    })
    assert result.passed, result.details


def test_midnight_is_a_valid_time_control(tmp_path):
    graph, path = _graph_file(tmp_path)
    turns = [
        {"kind": "event", "input": "session.start", "expect_node": "n_greet", "expect_outcome": "continue"},
        {"kind": "speech", "input": "book", "expect_node": "n_collect_party_size", "expect_outcome": "continue"},
        {"kind": "speech", "input": "eight", "expect_node": "n_collect_time", "expect_outcome": "continue"},
        {"kind": "speech", "input": "midnight", "expect_node": "n_confirm_booking", "expect_outcome": "continue", "expect_entities": {"reservation_time": "12 am"}},
    ]
    result = run_golden_conversation(load_core_lib(), {
        "fixture_id": "midnight-control",
        "tenant_id": graph["tenant_id"],
        "graph_id": graph["graph_id"],
        "graph_file": str(path),
        "turns": turns,
    })
    assert result.passed, result.details


def test_enum_requires_a_complete_phrase(tmp_path):
    def set_enum(graph):
        graph["entities"]["party_size"] = {"type": "enum", "values": ["small group"]}

    graph, path = _graph_file(tmp_path, set_enum)
    turns = [
        {"kind": "event", "input": "session.start", "expect_node": "n_greet", "expect_outcome": "continue"},
        {"kind": "speech", "input": "book", "expect_node": "n_collect_party_size", "expect_outcome": "continue"},
        {"kind": "speech", "input": "small groups", "expect_node": "n_collect_party_size", "expect_outcome": "continue", "expect_entities": {"party_size": None}},
        {"kind": "speech", "input": "a small group, please", "expect_node": "n_collect_time", "expect_outcome": "continue", "expect_entities": {"party_size": "small group"}},
    ]
    result = run_golden_conversation(load_core_lib(), {
        "fixture_id": "enum-complete-phrase",
        "tenant_id": graph["tenant_id"],
        "graph_id": graph["graph_id"],
        "graph_file": str(path),
        "turns": turns,
    })
    assert result.passed, result.details


def test_example_correction_clears_reservation_time(tmp_path):
    graph, path = _graph_file(tmp_path)
    assert "reservation_time" in graph["edges"][[edge["id"] for edge in graph["edges"]].index("e_confirm_change")]["clear_entities"]
    turns = [
        {"kind": "event", "input": "session.start", "expect_node": "n_greet", "expect_outcome": "continue"},
        {"kind": "speech", "input": "book", "expect_node": "n_collect_party_size", "expect_outcome": "continue"},
        {"kind": "speech", "input": "eight", "expect_node": "n_collect_time", "expect_outcome": "continue"},
        {"kind": "speech", "input": "7 pm", "expect_node": "n_confirm_booking", "expect_outcome": "continue", "expect_entities": {"reservation_time": "7 pm"}},
        {"kind": "speech", "input": "change", "expect_node": "n_collect_time", "expect_outcome": "continue", "expect_entities": {"reservation_time": None}},
    ]
    result = run_golden_conversation(load_core_lib(), {
        "fixture_id": "example-correction-clears-time",
        "tenant_id": graph["tenant_id"],
        "graph_id": graph["graph_id"],
        "graph_file": str(path),
        "turns": turns,
    })
    assert result.passed, result.details
