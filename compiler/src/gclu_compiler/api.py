from __future__ import annotations

from typing import Dict, List
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .ingest.audio import CallTurn, CallTranscript
from .ingest.markdown_kb import KBSection
from .models.graph_ir import CompiledGraphIR
from .stages.s1_domain_analysis import run_domain_analysis
from .stages.s2_decomposition import run_semantic_decomposition
from .stages.s4_linguistic_map import run_linguistic_mapping
from .stages.s5_verify import verify_graph_static

api = FastAPI(title="GCLU Compiler API", version="0.3.0")


class CompileRequest(BaseModel):
    graph: CompiledGraphIR
    kb_markdown: List[str] = Field(default_factory=list)
    call_utterances: List[str] = Field(default_factory=list)


@api.get("/health")
def health() -> dict:
    return {"status": "ok", "version": "0.3.0"}


@api.post("/verify")
def verify_endpoint(graph: CompiledGraphIR) -> dict:
    report = verify_graph_static(graph)
    if not report.passed:
        raise HTTPException(status_code=422, detail={"errors": report.errors, "warnings": report.warnings})
    return {"passed": True, "warnings": report.warnings}


@api.post("/compile")
def compile_endpoint(req: CompileRequest) -> dict:
    """Validate, normalise linguistic mappings, and package a graph payload."""
    sections = [KBSection(source=f"kb_{i}.md", heading="Policy", content=txt) for i, txt in enumerate(req.kb_markdown)]
    transcript = CallTranscript(
        source="api_upload",
        turns=[CallTurn(speaker="caller", text=u) for u in req.call_utterances],
    )
    manifest = run_domain_analysis(None, sections, [transcript] if req.call_utterances else [], req.graph.actions)
    _ = run_semantic_decomposition(None, manifest)
    ir = run_linguistic_mapping(None, req.graph, req.call_utterances)
    report = verify_graph_static(ir)
    if not report.passed:
        raise HTTPException(status_code=422, detail={"errors": report.errors, "warnings": report.warnings})
    return {"passed": True, "warnings": report.warnings, "package": ir.to_package_dict()}
