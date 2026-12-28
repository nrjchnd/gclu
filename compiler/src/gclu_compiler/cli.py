from __future__ import annotations

import json
from pathlib import Path
from typing import Optional
import typer

from .ingest.audio import ingest_transcript_file
from .ingest.discovery import discover_inputs
from .ingest.markdown_kb import parse_markdown_kb
from .ingest.openapi import import_openapi_actions
from .models.graph_ir import CompiledGraphIR
from .providers.factory import load_provider_from_config
from .stages.s1_domain_analysis import run_domain_analysis
from .stages.s2_decomposition import run_semantic_decomposition
from .stages.s3_graph_gen import run_graph_generation
from .stages.s4_linguistic_map import run_linguistic_mapping
from .stages.s5_verify import verify_graph_static
from .stages.s6_package import package_graph

app = typer.Typer(help="GCLU Graph Compiler CLI")


@app.command()
def verify(graph_file: Path = typer.Argument(..., help="Path to .gclu.json file")) -> None:
    """Run Stage 5 static verification on a compiled graph."""
    ir = CompiledGraphIR.model_validate(json.loads(graph_file.read_text(encoding="utf-8")))
    report = verify_graph_static(ir)
    for w in report.warnings:
        typer.echo(f"WARN: {w}")
    for e in report.errors:
        typer.echo(f"ERR:  {e}")
    if not report.passed:
        raise typer.Exit(code=1)
    typer.echo(f"PASS: {graph_file.name} verified successfully.")


@app.command()
def compile(
    graph_id: str = typer.Option(..., help="Target graph identifier"),
    tenant_id: str = typer.Option(..., help="Target tenant identifier"),
    revision: str = typer.Option("2026.12.27-1", help="Immutable revision tag"),
    kb_dir: Optional[Path] = typer.Option(None, help="Directory of .md knowledge base files"),
    calls_dir: Optional[Path] = typer.Option(None, help="Directory of call transcripts"),
    openapi_file: Optional[Path] = typer.Option(None, help="OpenAPI action spec"),
    providers_config: Path = typer.Option(Path("providers.example.yaml"), help="BYO LLM config YAML"),
    profile: Optional[str] = typer.Option(None, help="Provider profile (gemini/openai/anthropic/ollama)"),
    out_dir: Path = typer.Option(Path("dist"), help="Output directory"),
) -> None:
    """Run the 6-stage GCLU compilation pipeline."""
    kb_files = discover_inputs(kb_dir, {".md"}).accepted if kb_dir else []
    call_files = discover_inputs(calls_dir, {".txt", ".json", ".jsonl"}).accepted if calls_dir else []
    kb_sections = [s for p in kb_files for s in parse_markdown_kb(p)]
    transcripts = [ingest_transcript_file(p) for p in call_files]
    actions = import_openapi_actions(openapi_file) if openapi_file else {}

    reasoning = load_provider_from_config(providers_config, profile_name=profile, role="reasoning")
    fast = load_provider_from_config(providers_config, profile_name=profile, role="fast")

    manifest = run_domain_analysis(reasoning, kb_sections, transcripts, actions)
    decomp = run_semantic_decomposition(reasoning, manifest)
    ir = run_graph_generation(reasoning, graph_id, tenant_id, revision, manifest, decomp, actions)
    ir = run_linguistic_mapping(fast, ir)

    report = verify_graph_static(ir)
    if not report.passed:
        for e in report.errors:
            typer.echo(f"ERR: {e}")
        raise typer.Exit(code=1)

    pkg = package_graph(ir, out_dir)
    typer.echo(f"Compiled {pkg.graph_path} (sha256={pkg.sha256})")


if __name__ == "__main__":
    app()
