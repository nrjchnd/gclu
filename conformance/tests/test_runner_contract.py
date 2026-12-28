from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from runner import DRIVER_REGISTRY, ROOT, run_suite, validate_fixture_contract  # type: ignore


def test_manifest_matches_checked_in_inventory() -> None:
    inventory = validate_fixture_contract()
    assert len(inventory) == 12
    assert sum(row["category"] == "golden" for row in inventory.values()) == 9
    assert sum(row["category"] == "negative" for row in inventory.values()) == 3


def test_empty_inventory_cannot_pass_with_an_empty_manifest(tmp_path):
    (tmp_path / "golden").mkdir()
    (tmp_path / "negative").mkdir()
    manifest = {"fixtures": {}, "required_counts": {"golden": 0, "negative": 0, "cases": 0}}
    with pytest.raises(ValueError, match="empty"):
        validate_fixture_contract(tmp_path, manifest)


def test_contract_rejects_empty_turns_and_unknown_types(tmp_path: Path) -> None:
    fixtures = tmp_path / "fixtures"
    (fixtures / "golden").mkdir(parents=True)
    (fixtures / "negative").mkdir()
    invalid = {
        "fixture_id": "bad",
        "graph_file": "graph.json",
        "tenant_id": "tenant",
        "graph_id": "graph",
        "turns": [],
    }
    (fixtures / "golden" / "bad.json").write_text(json.dumps(invalid), encoding="utf-8")
    with pytest.raises(ValueError, match="non-empty"):
        validate_fixture_contract(fixtures, {"fixtures": {}, "required_counts": {"golden": 0, "negative": 0, "cases": 0}})

    invalid["turns"] = [{"kind": "video", "input": "x", "expect_node": "n", "expect_outcome": "continue"}]
    (fixtures / "golden" / "bad.json").write_text(json.dumps(invalid), encoding="utf-8")
    with pytest.raises(ValueError, match="unknown kind"):
        validate_fixture_contract(fixtures, {"fixtures": {}, "required_counts": {"golden": 0, "negative": 0, "cases": 0}})


def test_contract_rejects_missing_expectations_and_duplicate_ids(tmp_path: Path) -> None:
    fixtures = tmp_path / "fixtures"
    (fixtures / "golden").mkdir(parents=True)
    (fixtures / "negative").mkdir()
    row = {"fixture_id": "same", "graph_file": "graph.json", "tenant_id": "t", "graph_id": "g",
           "turns": [{"kind": "speech", "input": "hi"}]}
    p = fixtures / "golden" / "a.json"
    p.write_text(json.dumps(row), encoding="utf-8")
    with pytest.raises(ValueError, match="missing expected results"):
        validate_fixture_contract(fixtures, {"fixtures": {}, "required_counts": {"golden": 0, "negative": 0, "cases": 0}})
    row["turns"][0].update({"expect_node": "n", "expect_outcome": "continue"})
    p.write_text(json.dumps(row), encoding="utf-8")
    (fixtures / "golden" / "b.json").write_text(json.dumps(row), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate fixture_id"):
        validate_fixture_contract(fixtures, {"fixtures": {}, "required_counts": {"golden": 0, "negative": 0, "cases": 0}})


def test_driver_registry_advertises_core_livekit_asterisk() -> None:
    assert set(DRIVER_REGISTRY) == {"core", "livekit", "asterisk"}


def test_per_driver_reports_distinguish_execution_mode(tmp_path: Path) -> None:
    for runtime, expected_mode, report_name in (
        ("core", "direct_core", "baseline-report.json"),
        ("livekit", "room_worker", "livekit-report.json"),
        ("asterisk", "application_hooks", "asterisk-report.json"),
    ):
        results = run_suite(tmp_path, runtime=runtime)
        assert all(r.passed for r in results), f"{runtime} failed: {[r for r in results if not r.passed]}"
        data = json.loads((tmp_path / report_name).read_text(encoding="utf-8"))
        assert data["runtime"] == runtime
        assert data["execution_mode"] == expected_mode
        assert data["actual_counts"] == data["required_counts"]


def test_adapter_only_failure_leaves_core_green(monkeypatch, tmp_path: Path) -> None:
    def broken_livekit():
        raise RuntimeError("worker-only failure")

    def broken_asterisk():
        raise RuntimeError("hook-only failure")

    monkeypatch.setitem(DRIVER_REGISTRY, "livekit", broken_livekit)
    monkeypatch.setitem(DRIVER_REGISTRY, "asterisk", broken_asterisk)

    assert all(r.passed for r in run_suite(tmp_path, runtime="core"))
    with pytest.raises(RuntimeError, match="worker-only failure"):
        run_suite(tmp_path, runtime="livekit")
    with pytest.raises(RuntimeError, match="hook-only failure"):
        run_suite(tmp_path, runtime="asterisk")


def test_run_suite_keeps_legacy_default_signature() -> None:
    assert run_suite.__defaults__ == (None,)


@pytest.mark.parametrize("field,value", [
    ("input", None), ("expect_node", 7), ("expect_outcome", "unknown"),
    ("expect_action_count", True), ("expect_action_count", -1),
    ("expect_entities", {"party_size": 4}), ("expect_response_contains", None),
    ("action_result", None),
    ("action_result", {"success": "false", "payload": "{}", "expect_node": "n", "expect_outcome": "continue"}),
])
def test_contract_rejects_mistyped_expectations(tmp_path, field, value):
    (tmp_path / "golden").mkdir()
    turn = {"kind": "speech", "input": "yes", "expect_node": "n", "expect_outcome": "continue"}
    turn[field] = value
    fixture = {"fixture_id": "bad", "graph_file": "graph.json", "tenant_id": "t", "graph_id": "g", "turns": [turn]}
    (tmp_path / "golden/bad.json").write_text(json.dumps(fixture))
    manifest = {"fixtures": {"bad": {"category": "golden", "file": "bad.json", "turns": 1}},
                "required_counts": {"golden": 1, "negative": 0, "cases": 1}}
    with pytest.raises(ValueError):
        validate_fixture_contract(tmp_path, manifest)


@pytest.mark.parametrize("case_type", ["unknown_tenant", "bad_sha256"])
def test_negative_case_cannot_pass_when_graph_load_fails(case_type):
    from runner import run_negative_fixture

    class Fake:
        def gclu_engine_create(self, _): return 1
        def gclu_engine_load_graph_file(self, *_): return -3
        def gclu_engine_destroy(self, _): self.destroyed = True

    lib = Fake()
    result = run_negative_fixture(lib, {"cases": [{"name": "negative", "type": case_type, "graph_file": "missing.json"}]})
    assert len(result) == 1 and not result[0].passed
    assert "positive-control" in result[0].details
    assert lib.destroyed


def test_optional_completion_expectations_are_checked():
    from runner import _optional_mismatch
    from gclu_runtime import TurnResult
    result = TurnResult()
    result.response_text = b"completed"
    result.action_id = b"next"
    result.transfer_target = b"queue"

    class Fake:
        def gclu_session_get_entity(self, *_): return b"4"

    expected = {"expect_response_text": "completed", "expect_action_id": "next",
                "expect_transfer_target": "queue", "expect_action_count": 2,
                "expect_entities": {"party_size": "4"}}
    assert _optional_mismatch(Fake(), 1, result, expected, 2) is None
    for key in expected:
        wrong = dict(expected)
        wrong[key] = {"party_size": "5"} if key == "expect_entities" else None
        assert _optional_mismatch(Fake(), 1, result, wrong, 2) is not None

