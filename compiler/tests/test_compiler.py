from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Dict

from gclu_compiler.ingest.audio import ingest_transcript_file, scrub_pii
from gclu_compiler.ingest.markdown_kb import parse_markdown_kb
from gclu_compiler.ingest.openapi import import_openapi_actions
from gclu_compiler.models.graph_ir import CompiledGraphIR
from gclu_compiler.providers.base import LLMProvider
from gclu_compiler.providers.factory import load_provider_from_config
from gclu_compiler.stages.s1_domain_analysis import run_domain_analysis
from gclu_compiler.stages.s2_decomposition import run_semantic_decomposition
from gclu_compiler.stages.s3_graph_gen import run_graph_generation
from gclu_compiler.stages.s4_linguistic_map import run_linguistic_mapping
from gclu_compiler.stages.s5_verify import simulate_with_core, verify_graph_static
from gclu_compiler.stages.s6_package import package_graph


class MockRestaurantLLM(LLMProvider):
    provider_name = "mock"

    def __init__(self) -> None:
        super().__init__(model="mock-1", temperature=0.0)

    def complete_json(self, system_prompt: str, user_prompt: str, schema: Dict[str, Any]) -> Dict[str, Any]:
        if "Stage 1" in system_prompt:
            return {
                "domain_name": "demo-bistro",
                "objectives": ["Book a restaurant table", "Escalate to host"],
                "caller_intents": ["book_table", "speak_host"],
                "constraints": ["Confirm party_size and reservation_time before booking"],
            }
        if "Stage 2" in system_prompt:
            return {
                "intents": ["book_table", "speak_host"],
                "entities": {
                    "party_size": {"type": "integer", "pattern": "^[1-9][0-9]?$", "dtmf_pattern": "^[1-9]$"},
                    "reservation_time": {"type": "time", "pattern": "^([0-9]{1,2})(:[0-9]{2})?\\s*(am|pm)?$"},
                },
                "outcomes": ["booked", "transferred"],
            }
        if "Stage 3" in system_prompt:
            root = Path(__file__).resolve().parents[2]
            return json.loads((root / "modules" / "examples" / "restaurant-booking.gclu.json").read_text(encoding="utf-8"))
        return {"edge_expressions": {}}


def test_byo_llm_profiles_load() -> None:
    cfg = Path(__file__).resolve().parents[1] / "providers.example.yaml"
    for name in ("gemini", "openai", "anthropic", "ollama"):
        prov = load_provider_from_config(cfg, profile_name=name, role="reasoning")
        assert prov.provider_name == name


def test_ingest_kb_calls_and_openapi(tmp_path: Path) -> None:
    kb = tmp_path / "bistro.md"
    kb.write_text("# Table Reservations\nAsk for party size and time.\n# Host Escalation\nPress 0 for host.\n", encoding="utf-8")
    sections = parse_markdown_kb(kb)
    assert len(sections) == 2

    call_log = tmp_path / "call1.txt"
    call_log.write_text("Caller: Book a table, my email is test@example.com\nAgent: How many guests?\n", encoding="utf-8")
    tr = ingest_transcript_file(call_log, redact_pii=True)
    assert len(tr.turns) == 2
    assert "[REDACTED_EMAIL]" in tr.turns[0].text
    assert scrub_pii("Call 0412 345 678") == "Call [REDACTED_PHONE]"

    openapi = tmp_path / "api.yaml"
    openapi.write_text(
        "openapi: 3.0.0\nservers:\n  - url: https://api.demo-bistro.local\npaths:\n  /v1/reservations:\n    post:\n      operationId: act_book_table\n",
        encoding="utf-8",
    )
    actions = import_openapi_actions(openapi)
    assert "act_book_table" in actions
    assert actions["act_book_table"].method == "POST"


def test_end_to_end_compile_verify_package_and_simulate(tmp_path: Path) -> None:
    llm = MockRestaurantLLM()
    kb = tmp_path / "bistro.md"
    kb.write_text("# Reservations\nCollect party size and time.\n", encoding="utf-8")
    call_log = tmp_path / "call.txt"
    call_log.write_text("Caller: Book a table for eight at eight\n", encoding="utf-8")

    manifest = run_domain_analysis(llm, parse_markdown_kb(kb), [ingest_transcript_file(call_log)], {})
    decomp = run_semantic_decomposition(llm, manifest)
    ir = run_graph_generation(llm, "restaurant-booking", "demo-bistro", "2026.12.27-1", manifest, decomp, {})
    ir = run_linguistic_mapping(llm, ir, ["book a table"])

    report = verify_graph_static(ir)
    assert report.passed, report.errors

    pkg = package_graph(ir, tmp_path / "dist")
    assert pkg.graph_path.exists()
    assert pkg.sha256 == hashlib.sha256(pkg.graph_path.read_bytes()).hexdigest()

    # Simulate compiled graph directly on libgclu_core
    trace = simulate_with_core(
        ir,
        turns=[
            (2, "session.start"),
            (0, "book a table"),
            (0, "eight"),
            (0, "eight"),
            (1, "1"),
        ],
        action_success=True,
        action_payload='{"booking_ref":"B-101"}',
    )
    assert trace[-1] == (3, "n_done")


def test_static_verifier_rejects_unreachable_and_unbounded_loop() -> None:
    root = Path(__file__).resolve().parents[2]
    data = json.loads((root / "modules" / "examples" / "restaurant-booking.gclu.json").read_text(encoding="utf-8"))
    data["nodes"]["n_orphan"] = {"kind": "decision", "prompt": "Orphan", "max_retries": 0}
    data["edges"].append({"id": "e_orphan_loop", "from": "n_orphan", "to": "n_orphan"})
    ir = CompiledGraphIR.model_validate(data)
    report = verify_graph_static(ir)
    assert not report.passed
    assert any("Unreachable node 'n_orphan'" in e for e in report.errors)
    assert any("Unbounded self-loop at 'n_orphan'" in e for e in report.errors)


def test_static_verifier_rejects_ambiguous_edges_and_api_compile() -> None:
    from fastapi.testclient import TestClient
    from gclu_compiler.api import api

    root = Path(__file__).resolve().parents[2]
    data = json.loads((root / "modules" / "examples" / "restaurant-booking.gclu.json").read_text(encoding="utf-8"))
    # Create an ambiguous duplicate exact expression at same priority
    data["edges"].append({
        "id": "e_ambig",
        "from": "n_greet",
        "to": "n_escalate",
        "priority": 10,
        "expressions": {"exact": ["book"]},
    })
    ir_bad = CompiledGraphIR.model_validate(data)
    rep = verify_graph_static(ir_bad)
    assert not rep.passed
    assert any("Ambiguous exact expression 'book'" in e for e in rep.errors)

    client = TestClient(api)
    good_data = json.loads((root / "modules" / "examples" / "restaurant-booking.gclu.json").read_text(encoding="utf-8"))
    resp = client.post("/compile", json={"graph": good_data, "kb_markdown": ["# Bistro\nBook tables"], "call_utterances": ["book a table"]})
    assert resp.status_code == 200
    assert resp.json()["passed"] is True
