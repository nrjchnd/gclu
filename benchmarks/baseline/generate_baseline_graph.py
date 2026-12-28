#!/usr/bin/env python3
"""Compile baseline sample KB + transcripts into an immutable .gclu.json + .jepa.json pair."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "compiler" / "src"))
sys.path.insert(0, str(ROOT / "jepa" / "src"))

from gclu_compiler.ingest.audio import CallTranscript, CallTurn
from gclu_compiler.ingest.markdown_kb import KBSection
from gclu_compiler.models.graph_ir import (
    ActionDef,
    CompiledGraphIR,
    EdgeDef,
    EdgeExpressions,
    EntityDef,
    NodeDef,
)
from gclu_compiler.stages.s1_domain_analysis import run_domain_analysis
from gclu_compiler.stages.s2_decomposition import run_semantic_decomposition
from gclu_compiler.stages.s4_linguistic_map import run_linguistic_mapping
from gclu_compiler.stages.s5_verify import verify_graph_static
from gclu_jepa.indexer import build_jepa_index

BASE_DIR = Path(__file__).resolve().parent


def main() -> None:
    kb_text = (BASE_DIR / "sample_kb.md").read_text(encoding="utf-8")
    sample = json.loads((BASE_DIR / "sample_transcript.json").read_text(encoding="utf-8"))

    sections = [KBSection(source="sample_kb.md", heading="Clinic KB", content=kb_text)]
    utterances = [t["text"] for c in sample["calls"] for t in c["turns"]]
    transcripts = [
        CallTranscript(
            source=c["call_id"],
            turns=[CallTurn(speaker=t["speaker"], text=t["text"]) for t in c["turns"]],
        )
        for c in sample["calls"]
    ]

    ir = CompiledGraphIR(
        spec_version="0.3",
        graph_id=sample["graph_id"],
        revision=sample["revision"],
        tenant_id=sample["tenant_id"],
        locale=sample["locale"],
        entry_node="n_greet",
        entities={
            "appt_day": EntityDef(
                type="string",
                pattern="^(monday|tuesday|wednesday|thursday|friday|[1-5])$",
                dtmf_pattern="^[1-5]$",
            ),
            "appt_slot": EntityDef(
                type="string",
                pattern="^(morning|afternoon|[1-2])$",
                dtmf_pattern="^[1-2]$",
            ),
        },
        actions={
            "act_book_appt": ActionDef(
                type="http_api",
                endpoint="http://mock-reservation-api:8080/v1/appointments",
                method="POST",
                required_entities=["appt_day", "appt_slot"],
                timeout_ms=2000,
                max_retries=1,
            ),
            "act_transfer_nurse": ActionDef(
                type="transfer",
                endpoint="sip:nurse@demo-clinic.local",
                timeout_ms=5000,
            ),
        },
        nodes={
            "n_greet": NodeDef(
                kind="entry",
                prompt="Welcome to Demo Clinic. Would you like to book an appointment or speak to a nurse?",
                barge_in=True,
                semantic_summary="Greeting and intent selection between appointment booking and nurse triage",
            ),
            "n_collect_day": NodeDef(
                kind="collect",
                prompt="Which weekday would you like your appointment?",
                barge_in=True,
                max_retries=2,
                semantic_summary="Collect preferred weekday for clinic appointment",
            ),
            "n_collect_slot": NodeDef(
                kind="collect",
                prompt="Would you prefer morning or afternoon?",
                barge_in=True,
                max_retries=2,
                semantic_summary="Collect morning or afternoon appointment time slot",
            ),
            "n_confirm": NodeDef(
                kind="decision",
                prompt="Confirming your appointment on {appt_day} ({appt_slot}). Should I book that?",
                barge_in=True,
                semantic_summary="Confirm weekday and time slot before booking",
            ),
            "n_exec_book": NodeDef(
                kind="action",
                action_id="act_book_appt",
                semantic_summary="Execute clinic appointment booking API",
            ),
            "n_done": NodeDef(
                kind="terminal",
                prompt="Your appointment is booked for {appt_day} ({appt_slot}).",
                semantic_summary="Successful appointment booking completion",
            ),
            "n_recover": NodeDef(
                kind="recovery",
                prompt="I did not catch that. Please try again or press 0 for the nurse.",
                semantic_summary="Clarification and DTMF fallback for unresolved input",
            ),
            "n_escalate": NodeDef(
                kind="terminal",
                action_id="act_transfer_nurse",
                prompt="Transferring you to the triage nurse now.",
                semantic_summary="Human nurse triage escalation",
            ),
        },
        edges=[
            EdgeDef(
                id="e_greet_book",
                from_node="n_greet",
                to_node="n_collect_day",
                priority=10,
                expressions=EdgeExpressions(
                    exact=["book", "book an appointment", "appointment"],
                    synonyms=["schedule", "visit", "doctor"],
                    dtmf=["1"],
                ),
            ),
            EdgeDef(
                id="e_greet_nurse",
                from_node="n_greet",
                to_node="n_escalate",
                priority=20,
                expressions=EdgeExpressions(
                    exact=["nurse", "speak to a nurse", "triage", "operator"],
                    dtmf=["0"],
                ),
            ),
            EdgeDef(
                id="e_day_ok",
                from_node="n_collect_day",
                to_node="n_collect_slot",
                priority=10,
                extract_entities=["appt_day"],
                guards=["entity_present('appt_day')", "entity_fresh('appt_day')"],
            ),
            EdgeDef(
                id="e_slot_ok",
                from_node="n_collect_slot",
                to_node="n_confirm",
                priority=10,
                extract_entities=["appt_slot"],
                guards=["entity_present('appt_slot')", "entity_fresh('appt_slot')"],
            ),
            EdgeDef(
                id="e_confirm_yes",
                from_node="n_confirm",
                to_node="n_exec_book",
                priority=10,
                expressions=EdgeExpressions(exact=["yes", "confirm", "correct"], dtmf=["1"]),
            ),
            EdgeDef(
                id="e_confirm_no",
                from_node="n_confirm",
                to_node="n_collect_slot",
                priority=20,
                expressions=EdgeExpressions(exact=["no", "change"], dtmf=["2"]),
                clear_entities=["appt_slot"],
            ),
            EdgeDef(
                id="e_book_ok",
                from_node="n_exec_book",
                to_node="n_done",
                priority=10,
                guards=["action_success == true"],
            ),
            EdgeDef(
                id="e_book_fail",
                from_node="n_exec_book",
                to_node="n_escalate",
                priority=20,
                guards=["action_success == false"],
            ),
            EdgeDef(
                id="e_recover_0",
                from_node="n_recover",
                to_node="n_escalate",
                priority=10,
                expressions=EdgeExpressions(dtmf=["0"]),
            ),
        ],
    )

    manifest = run_domain_analysis(None, sections, transcripts, ir.actions)
    _ = run_semantic_decomposition(None, manifest)
    ir = run_linguistic_mapping(None, ir, utterances)
    report = verify_graph_static(ir)
    if not report.passed:
        raise RuntimeError(f"Static verification failed: {report.errors}")

    pkg = ir.to_package_dict()
    out_graph = BASE_DIR / "baseline-compiled.gclu.json"
    raw = (json.dumps(pkg, indent=2) + "\n").encode("utf-8")
    out_graph.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()

    out_jepa = build_jepa_index(out_graph, BASE_DIR / "baseline-compiled.jepa.json")
    print(f"Generated {out_graph.name} (sha256={sha[:16]}...) and {out_jepa.name}")


if __name__ == "__main__":
    main()
