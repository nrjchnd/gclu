from __future__ import annotations

import ctypes
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple
import json
import networkx as nx
from ..models.graph_ir import CompiledGraphIR, validate_against_schema


@dataclass
class VerificationReport:
    passed: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


def verify_graph_static(graph: CompiledGraphIR) -> VerificationReport:
    """Stage 5 static verification: schema, reachability, cycles, recovery coverage, references."""
    errors: List[str] = []
    warnings: List[str] = []

    try:
        validate_against_schema(graph.to_package_dict())
    except Exception as exc:
        errors.append(f"Schema validation failed: {exc}")

    if graph.entry_node not in graph.nodes:
        errors.append(f"Missing entry_node '{graph.entry_node}'")
        return VerificationReport(passed=False, errors=errors, warnings=warnings)

    g = nx.DiGraph()
    for nid in graph.nodes:
        g.add_node(nid)
    for edge in graph.edges:
        if edge.from_node not in graph.nodes:
            errors.append(f"Edge '{edge.id}' references unknown source node '{edge.from_node}'")
        if edge.to_node not in graph.nodes:
            errors.append(f"Edge '{edge.id}' references unknown target node '{edge.to_node}'")
        if edge.from_node in graph.nodes and edge.to_node in graph.nodes:
            g.add_edge(edge.from_node, edge.to_node, id=edge.id)

    for nid, node in graph.nodes.items():
        if node.action_id and node.action_id not in graph.actions:
            errors.append(f"Node '{nid}' references unknown action '{node.action_id}'")

    reachable = nx.descendants(g, graph.entry_node) | {graph.entry_node}
    for nid, node in graph.nodes.items():
        if nid not in reachable and node.kind != "recovery":
            errors.append(f"Unreachable node '{nid}' from entry '{graph.entry_node}'")

    # Check cycles without bounded retry/guard
    for cycle in nx.simple_cycles(g):
        if len(cycle) == 1 and graph.nodes[cycle[0]].max_retries <= 0:
            errors.append(f"Unbounded self-loop at '{cycle[0]}' with max_retries <= 0")
        elif len(cycle) > 1:
            warnings.append(f"Cycle detected across nodes {cycle}; verify retry limits")

    has_terminal = any(n.kind == "terminal" for n in graph.nodes.values())
    if not has_terminal:
        errors.append("Graph has no terminal node")

    has_recovery = any(n.kind == "recovery" for n in graph.nodes.values())
    if not has_recovery:
        warnings.append("Graph has no recovery node")

    # P8-10: Detect overlapping exact/dtmf rules across outgoing edges of the same node
    seen_exact: dict[tuple[str, int, str], str] = {}
    seen_dtmf: dict[tuple[str, int, str], str] = {}
    for edge in graph.edges:
        for ex in edge.expressions.exact:
            key = (edge.from_node, edge.priority, ex.strip().lower())
            if key in seen_exact:
                errors.append(
                    f"Ambiguous exact expression '{ex}' at node '{edge.from_node}' "
                    f"between edges '{seen_exact[key]}' and '{edge.id}'"
                )
            else:
                seen_exact[key] = edge.id
        for d in edge.expressions.dtmf:
            key = (edge.from_node, edge.priority, d.strip())
            if key in seen_dtmf:
                errors.append(
                    f"Ambiguous DTMF '{d}' at node '{edge.from_node}' "
                    f"between edges '{seen_dtmf[key]}' and '{edge.id}'"
                )
            else:
                seen_dtmf[key] = edge.id

    return VerificationReport(passed=len(errors) == 0, errors=errors, warnings=warnings)


class _TurnResult(ctypes.Structure):
    _fields_ = [
        ("outcome", ctypes.c_int),
        ("current_node_id", ctypes.c_char_p),
        ("response_text", ctypes.c_char_p),
        ("audio_ref", ctypes.c_char_p),
        ("action_id", ctypes.c_char_p),
        ("transfer_target", ctypes.c_char_p),
        ("barge_in", ctypes.c_int),
        ("used_jepa_fallback", ctypes.c_int),
    ]


def find_libgclu_core() -> Optional[Path]:
    root = Path(__file__).resolve().parents[4]
    candidates = [
        root / "modules" / "core" / "build" / "gclu_core.dll",
        root / "modules" / "core" / "build" / "libgclu_core.so",
        root / "modules" / "core" / "build" / "libgclu_core.dylib",
    ]
    for c in candidates:
        if c.exists():
            return c
    return None


def simulate_with_core(
    graph: CompiledGraphIR,
    turns: List[Tuple[int, str]],
    action_success: bool = True,
    action_payload: str = "{}",
    lib_path: Optional[Path] = None,
) -> List[Tuple[int, str]]:
    """Simulate a conversation using libgclu_core shared library via ctypes."""
    lib_file = lib_path or find_libgclu_core()
    if lib_file is None or not lib_file.exists():
        raise FileNotFoundError("libgclu_core shared library not found; build modules/core first")

    lib = ctypes.CDLL(str(lib_file))
    lib.gclu_engine_create.argtypes = [ctypes.c_void_p]
    lib.gclu_engine_create.restype = ctypes.c_void_p
    lib.gclu_engine_load_graph_file.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.gclu_engine_load_graph_file.restype = ctypes.c_int
    lib.gclu_engine_destroy.argtypes = [ctypes.c_void_p]
    lib.gclu_session_start.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.gclu_session_start.restype = ctypes.c_void_p
    lib.gclu_session_step.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p, ctypes.POINTER(_TurnResult)]
    lib.gclu_session_step.restype = ctypes.c_int
    lib.gclu_session_action_result.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p, ctypes.POINTER(_TurnResult)]
    lib.gclu_session_action_result.restype = ctypes.c_int
    lib.gclu_session_end.argtypes = [ctypes.c_void_p]

    with tempfile.NamedTemporaryFile("w", suffix=".gclu.json", delete=False, encoding="utf-8") as tmp:
        tmp.write(json.dumps(graph.to_package_dict(), indent=2))
        tmp_path = Path(tmp.name)

    engine = lib.gclu_engine_create(None)
    try:
        rc = lib.gclu_engine_load_graph_file(engine, str(tmp_path).encode("utf-8"), None)
        if rc != 0:
            raise RuntimeError(f"libgclu_core rejected graph (rc={rc})")

        sess = lib.gclu_session_start(
            engine,
            graph.tenant_id.encode("utf-8"),
            graph.graph_id.encode("utf-8"),
            b"sim-001",
        )
        if not sess:
            raise RuntimeError("Failed to start simulation session")

        trace: List[Tuple[int, str]] = []
        res = _TurnResult()
        try:
            for kind, text in turns:
                rc = lib.gclu_session_step(sess, kind, text.encode("utf-8"), ctypes.byref(res))
                if rc != 0:
                    raise RuntimeError(f"gclu_session_step failed (rc={rc})")
                trace.append((res.outcome, res.current_node_id.decode("utf-8")))
                if res.outcome == 1:  # GCLU_OUTCOME_ACTION
                    rc = lib.gclu_session_action_result(
                        sess, 1 if action_success else 0, action_payload.encode("utf-8"), ctypes.byref(res)
                    )
                    if rc != 0:
                        raise RuntimeError(f"gclu_session_action_result failed (rc={rc})")
                    trace.append((res.outcome, res.current_node_id.decode("utf-8")))
            return trace
        finally:
            lib.gclu_session_end(sess)
    finally:
        lib.gclu_engine_destroy(engine)
        tmp_path.unlink(missing_ok=True)
