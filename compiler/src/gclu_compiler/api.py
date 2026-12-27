from __future__ import annotations

from fastapi import FastAPI, HTTPException
from .models.graph_ir import CompiledGraphIR
from .stages.s5_verify import verify_graph_static

api = FastAPI(title="GCLU Compiler API", version="0.3.0")


@api.get("/health")
def health() -> dict:
    return {"status": "ok", "version": "0.3.0"}


@api.post("/verify")
def verify_endpoint(graph: CompiledGraphIR) -> dict:
    report = verify_graph_static(graph)
    if not report.passed:
        raise HTTPException(status_code=422, detail={"errors": report.errors, "warnings": report.warnings})
    return {"passed": True, "warnings": report.warnings}
