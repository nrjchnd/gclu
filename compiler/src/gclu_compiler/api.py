from __future__ import annotations

import json
import os
import threading
import time
from typing import Dict, List, Optional
from fastapi import FastAPI, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .graph_host import GraphHostRegistry

from .ingest.audio import CallTurn, CallTranscript
from .ingest.markdown_kb import KBSection
from .models.graph_ir import CompiledGraphIR
from .privacy import redact_text
from .stages.s1_domain_analysis import run_domain_analysis
from .stages.s2_decomposition import run_semantic_decomposition
from .stages.s4_linguistic_map import run_linguistic_mapping
from .stages.s5_verify import verify_graph_static

api = FastAPI(title="GCLU Compiler API", version="0.3.0")

MAX_REQUEST_BYTES = 512 * 1024
MAX_CONCURRENT_JOBS = 4
_JOB_SEMAPHORE = threading.BoundedSemaphore(MAX_CONCURRENT_JOBS)
_AUDIT_LOG: List[dict] = []
_AUDIT_RETENTION_S = 3600.0


def configure_api_auth(tokens_by_tenant: Optional[Dict[str, str]] = None) -> None:
    """Configure per-tenant bearer tokens for private compiler deployment tests."""
    if tokens_by_tenant is None:
        api.state.tenant_tokens = {}
    else:
        api.state.tenant_tokens = dict(tokens_by_tenant)


def _authorize(x_gclu_tenant: Optional[str], authorization: Optional[str], graph_tenant: str) -> str:
    tokens: Dict[str, str] = getattr(api.state, "tenant_tokens", {})
    if tokens:
        if not x_gclu_tenant or not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="missing_tenant_credentials")
        token = authorization.split(" ", 1)[1].strip()
        if tokens.get(x_gclu_tenant) != token:
            raise HTTPException(status_code=403, detail="invalid_tenant_token")
        if graph_tenant != x_gclu_tenant:
            raise HTTPException(status_code=403, detail="tenant_mismatch")
        return x_gclu_tenant
    return graph_tenant


def _record_audit(event: dict, now: Optional[float] = None) -> None:
    ts = now if now is not None else time.time()
    _AUDIT_LOG.append({**event, "timestamp": ts})
    cutoff = ts - _AUDIT_RETENTION_S
    _AUDIT_LOG[:] = [e for e in _AUDIT_LOG if e["timestamp"] >= cutoff]


class CompileRequest(BaseModel):
    graph: CompiledGraphIR
    kb_markdown: List[str] = Field(default_factory=list)
    call_utterances: List[str] = Field(default_factory=list)


@api.get("/health")
def health() -> dict:
    return {"status": "ok", "version": "0.3.0"}


@api.post("/verify")
async def verify_endpoint(
    request: Request,
    graph: CompiledGraphIR,
    x_gclu_tenant: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
) -> dict:
    body = await request.body()
    if len(body) > MAX_REQUEST_BYTES:
        raise HTTPException(status_code=413, detail="request_too_large")
    _authorize(x_gclu_tenant, authorization, graph.tenant_id)
    report = verify_graph_static(graph)
    if not report.passed:
        raise HTTPException(status_code=422, detail={"errors": report.errors, "warnings": report.warnings})
    return {"passed": True, "warnings": report.warnings}


@api.post("/compile")
async def compile_endpoint(
    request: Request,
    req: CompileRequest,
    x_gclu_tenant: Optional[str] = Header(default=None),
    authorization: Optional[str] = Header(default=None),
) -> dict:
    """Validate, redact sensitive inputs, normalise linguistic mappings, and package a graph payload."""
    body = await request.body()
    if len(body) > MAX_REQUEST_BYTES:
        raise HTTPException(status_code=413, detail="request_too_large")
    tenant = _authorize(x_gclu_tenant, authorization, req.graph.tenant_id)

    if not _JOB_SEMAPHORE.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="concurrency_limit_exceeded")
    try:
        redacted_kb = []
        for txt in req.kb_markdown:
            clean, evt = redact_text(txt, tenant_id=tenant, sink="compiler_kb")
            _record_audit(evt.to_dict())
            redacted_kb.append(clean)
        redacted_utt = []
        for u in req.call_utterances:
            clean, evt = redact_text(u, tenant_id=tenant, sink="compiler_utterance")
            _record_audit(evt.to_dict())
            redacted_utt.append(clean)

        sections = [KBSection(source=f"kb_{i}.md", heading="Policy", content=txt) for i, txt in enumerate(redacted_kb)]
        transcript = CallTranscript(
            source="api_upload",
            turns=[CallTurn(speaker="caller", text=u) for u in redacted_utt],
        )
        manifest = run_domain_analysis(None, sections, [transcript] if redacted_utt else [], req.graph.actions)
        _ = run_semantic_decomposition(None, manifest)
        ir = run_linguistic_mapping(None, req.graph, redacted_utt)
        report = verify_graph_static(ir)
        if not report.passed:
            raise HTTPException(status_code=422, detail={"errors": report.errors, "warnings": report.warnings})
        pkg = ir.to_package_dict()
        raw = json.dumps(pkg).encode("utf-8")
        _get_registry().register_graph_bytes(raw)
        return {"passed": True, "warnings": report.warnings, "package": pkg}
    finally:
        _JOB_SEMAPHORE.release()


def _get_registry() -> GraphHostRegistry:
    reg = getattr(api.state, "graph_host", None)
    if reg is None:
        reg = GraphHostRegistry()
        api.state.graph_host = reg
    return reg


@api.get("/v1/graphs")
def list_hosted_graphs() -> dict:
    return {"graphs": _get_registry().list_graphs()}


@api.get("/v1/graphs/resolve")
def resolve_hosted_graph(
    request: Request,
    did: str = "",
    dnis: str = "",
    ani: str = "",
    tenant: str = "",
    graph_id: str = "",
    authorization: Optional[str] = Header(default=None),
) -> Response:
    reg = _get_registry()
    found = reg.resolve(
        did=did or dnis,
        ani=ani,
        tenant=tenant,
        graph_id=graph_id,
        headers=dict(request.headers),
    )
    if not found:
        raise HTTPException(status_code=404, detail="graph_not_found")
    raw, doc, digest = found
    _authorize(doc["tenant_id"], authorization, doc["tenant_id"])
    return Response(
        content=raw,
        media_type="application/json",
        headers={
            "X-GCLU-SHA256": digest,
            "X-GCLU-Tenant": doc["tenant_id"],
            "X-GCLU-Graph": doc["graph_id"],
            "X-GCLU-Revision": doc.get("revision", ""),
        },
    )
