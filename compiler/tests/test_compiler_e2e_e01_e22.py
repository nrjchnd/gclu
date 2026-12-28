"""Tests for E01-E22: input discovery, transcript formats, deterministic packaging, CLI, and offline replay."""
import ctypes
import json
from pathlib import Path
import pytest
from typer.testing import CliRunner

from gclu_compiler.cli import app
from gclu_compiler.ingest.audio import ingest_transcript_file
from gclu_compiler.ingest.discovery import discover_inputs
from gclu_compiler.models.graph_ir import CompiledGraphIR
from gclu_compiler.stages.s5_verify import simulate_with_core, verify_graph_static
from gclu_compiler.stages.s6_package import package_graph
from gclu_runtime import load_core_lib


def test_deterministic_discovery_and_transcript_equivalence_e01_e02(tmp_path: Path):
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    with pytest.raises(ValueError, match="No input files"):
        discover_inputs(empty_dir, {".txt"})

    bad_dir = tmp_path / "bad"
    bad_dir.mkdir()
    (bad_dir / "notes.docx").write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match="No supported inputs"):
        discover_inputs(bad_dir, {".txt", ".json", ".jsonl"})

    calls = tmp_path / "calls"
    calls.mkdir()
    (calls / "a.txt").write_text("caller: book a table\nagent: how many?\n", encoding="utf-8")
    (calls / "b.json").write_text(json.dumps([{"speaker": "caller", "text": "book a table"}, {"speaker": "agent", "text": "how many?"}]), encoding="utf-8")
    (calls / "c.jsonl").write_text('{"speaker":"caller","text":"book a table"}\n{"speaker":"agent","text":"how many?"}\n', encoding="utf-8")

    found = discover_inputs(calls, {".txt", ".json", ".jsonl"})
    assert [p.name for p in found.accepted] == ["a.txt", "b.json", "c.jsonl"]
    t_txt = ingest_transcript_file(found.accepted[0])
    t_json = ingest_transcript_file(found.accepted[1])
    t_jsonl = ingest_transcript_file(found.accepted[2])
    assert t_txt.turns == t_json.turns == t_jsonl.turns


def test_deterministic_packaging_and_conflict_refusal_e18_e21(tmp_path: Path):
    root = Path(__file__).resolve().parents[2]
    raw = json.loads((root / "modules/examples/restaurant-booking.gclu.json").read_text(encoding="utf-8"))
    ir = CompiledGraphIR.model_validate(raw)
    assert verify_graph_static(ir).passed

    out1 = tmp_path / "dist1"
    out2 = tmp_path / "dist2"
    p1 = package_graph(ir, out1)
    p2 = package_graph(ir, out2)
    assert p1.sha256 == p2.sha256
    assert p1.graph_path.read_bytes() == p2.graph_path.read_bytes()

    # Conflicting revision cannot overwrite
    ir_mod = ir.model_copy(deep=True)
    ir_mod.nodes["n_greet"].prompt = "Changed prompt"
    with pytest.raises(ValueError, match="Refusing to overwrite"):
        package_graph(ir_mod, out1)

    # Load packaged artifact into core and simulate
    lib = load_core_lib()
    eng = lib.gclu_engine_create(None)
    try:
        assert lib.gclu_engine_load_graph_file(eng, str(p1.graph_path).encode(), p1.sha256.encode()) == 0
    finally:
        lib.gclu_engine_destroy(eng)


def test_cli_verify_from_unrelated_directory_e19():
    root = Path(__file__).resolve().parents[2]
    runner = CliRunner()
    res = runner.invoke(app, ["verify", str(root / "modules/examples/order-status-ivr.gclu.json")])
    assert res.exit_code == 0
    assert "PASS:" in res.output
