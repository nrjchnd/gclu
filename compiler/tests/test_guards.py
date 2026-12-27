from __future__ import annotations

import pytest
import json
from pathlib import Path

from gclu_compiler.models.graph_ir import CompiledGraphIR
from gclu_compiler.stages.guards import GuardError, validate_guard
from gclu_compiler.stages.s5_verify import verify_graph_static


def test_shared_guard_vectors():
    path = Path(__file__).resolve().parents[2] / "conformance/fixtures/semantics/guards.json"
    for vector in json.loads(path.read_text(encoding="utf-8"))["vectors"]:
        if "guard" not in vector:
            continue
        if vector["expected"]["valid"]:
            validate_guard(vector["guard"], {"party_size", "reservation_time"})
        else:
            with pytest.raises(GuardError) as exc:
                validate_guard(vector["guard"], {"party_size", "reservation_time"})
            assert exc.value.code == vector["expected"]["error"]


@pytest.mark.parametrize("source", [
    "entity_present('party_size') and (entity_fresh(\"reservation_time\") || action_success == true)",
    "not (entity_present('reservation_time') or action_success == true)",
    "party_size >= -1.2e+2 && party_size != null",
])
def test_guard_parser_accepts_full_grammar(source: str) -> None:
    validate_guard(source, {"party_size", "reservation_time"})


@pytest.mark.parametrize("source", [
    "action_success = true",
    "party_size > 1 < 9",
    "action_success == true maybe",
    "party_size == 01",
    "party_size == 1e999",
    "party_size '==' 1",
    "party_size == 1 'and' party_size == 2",
    "é == 1",
    "entity_present('party_size') junk",
    "not " + "not " * 65 + "party_size == 2",
])
def test_guard_parser_rejects_malformed_or_overdeep_input(source: str) -> None:
    with pytest.raises(GuardError):
        validate_guard(source, {"party_size"})


@pytest.mark.parametrize("source,code", [
    ("has_entity('party_size')", "unknown_guard_function"),
    ("entity_present('missing')", "unknown_guard_reference"),
    ("unknown_value == true", "unknown_guard_reference"),
])
def test_guard_parser_rejects_unknown_references(source: str, code: str) -> None:
    with pytest.raises(GuardError) as exc:
        validate_guard(source, {"party_size"})
    assert exc.value.code == code


def test_static_verifier_reports_each_invalid_guard_with_edge_id() -> None:
    graph = CompiledGraphIR(
        graph_id="guards", revision="1", tenant_id="test", entry_node="start",
        entities={"party_size": {"type": "integer"}},
        nodes={"start": {"kind": "entry"}, "end": {"kind": "terminal"}},
        edges=[
            {"id": "edge-bad-syntax", "from": "start", "to": "end", "guards": ["party_size = 4"]},
            {"id": "edge-bad-reference", "from": "start", "to": "end", "guards": ["unknown == true"]},
        ],
    )
    report = verify_graph_static(graph)
    assert not report.passed
    assert any("edge-bad-syntax" in error and "invalid_guard_syntax" in error for error in report.errors)
    assert any("edge-bad-reference" in error and "unknown_guard_reference" in error for error in report.errors)
