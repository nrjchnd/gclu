from __future__ import annotations

import ctypes
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple
import json
from ..models.graph_ir import CompiledGraphIR, validate_against_schema
from .guards import validate_graph_guards
from gclu_runtime import TurnResult, load_core_lib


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

    errors.extend(validate_graph_guards(graph))

    if graph.entry_node not in graph.nodes:
        errors.append(f"Missing entry_node '{graph.entry_node}'")
        return VerificationReport(passed=False, errors=errors, warnings=warnings)

    adjacency = {nid: [] for nid in graph.nodes}
    reverse = {nid: [] for nid in graph.nodes}
    edge_by_pair: dict[tuple[str, str], list] = {}
    for edge in graph.edges:
        for name in edge.extract_entities + edge.clear_entities:
            if name not in graph.entities:
                errors.append(f"Edge '{edge.id}' references unknown entity '{name}'")
        if edge.from_node not in graph.nodes:
            errors.append(f"Edge '{edge.id}' references unknown source node '{edge.from_node}'")
        if edge.to_node not in graph.nodes:
            errors.append(f"Edge '{edge.id}' references unknown target node '{edge.to_node}'")
        if edge.from_node in graph.nodes and edge.to_node in graph.nodes:
            adjacency[edge.from_node].append(edge.to_node)
            reverse[edge.to_node].append(edge.from_node)
            edge_by_pair.setdefault((edge.from_node, edge.to_node), []).append(edge)

    for nid, node in graph.nodes.items():
        if node.action_id and node.action_id not in graph.actions:
            errors.append(f"Node '{nid}' references unknown action '{node.action_id}'")

    # Subgraph calls and implicit recovery/escalation participate in reachability
    # and cycle analysis even when they are not ordinary user edges.
    implicit_transitions: set[tuple[str, str]] = set()
    recovery_node_id = next((nid for nid, n in graph.nodes.items() if n.kind == "recovery"), None)
    escalate_node_id = next(
        (nid for nid, n in graph.nodes.items() if n.kind == "terminal" and n.action_id),
        None,
    )
    for nid, node in graph.nodes.items():
        if node.kind == "subgraph":
            if not node.subgraph_id or node.subgraph_id not in graph.nodes:
                errors.append(f"Node '{nid}' references unknown subgraph '{node.subgraph_id}'")
            else:
                if node.subgraph_id not in adjacency[nid]:
                    adjacency[nid].append(node.subgraph_id)
                    reverse[node.subgraph_id].append(nid)
                implicit_transitions.add((nid, node.subgraph_id))
                # Model implicit return from any terminal reachable inside the subgraph back to caller
                if any(e.from_node == nid for e in graph.edges):
                    sub_seen = {node.subgraph_id}
                    sub_q = [node.subgraph_id]
                    while sub_q:
                        cur_sub = sub_q.pop()
                        if graph.nodes[cur_sub].kind == "terminal":
                            if nid not in adjacency[cur_sub]:
                                adjacency[cur_sub].append(nid)
                                reverse[nid].append(cur_sub)
                            implicit_transitions.add((cur_sub, nid))
                        for e in graph.edges:
                            if e.from_node == cur_sub and e.to_node in graph.nodes and e.to_node not in sub_seen:
                                sub_seen.add(e.to_node)
                                sub_q.append(e.to_node)

    # Implicit recovery on retry exhaustion (non-automatic, requires user turns)
    non_automatic_implicit: set[tuple[str, str]] = set()
    if recovery_node_id:
        for nid, node in graph.nodes.items():
            if node.kind != "recovery" and any(e.from_node == nid for e in graph.edges):
                if recovery_node_id not in adjacency[nid]:
                    adjacency[nid].append(recovery_node_id)
                    reverse[recovery_node_id].append(nid)
                non_automatic_implicit.add((nid, recovery_node_id))
        if escalate_node_id:
            if escalate_node_id not in adjacency[recovery_node_id]:
                adjacency[recovery_node_id].append(escalate_node_id)
                reverse[escalate_node_id].append(recovery_node_id)
            non_automatic_implicit.add((recovery_node_id, escalate_node_id))

    reachable = {graph.entry_node}
    pending = [graph.entry_node]
    while pending:
        current = pending.pop()
        for target in adjacency[current]:
            if target not in reachable:
                reachable.add(target)
                pending.append(target)
    for nid, node in graph.nodes.items():
        if nid not in reachable and node.kind != "recovery":
            errors.append(f"Unreachable node '{nid}' from entry '{graph.entry_node}'")

    # Kosaraju SCC is linear in nodes and edges and emits at most one bounded
    # diagnostic per component (simple-cycle enumeration can be exponential).
    seen: set[str] = set()
    order: list[str] = []
    for start in graph.nodes:
        if start in seen:
            continue
        seen.add(start)
        stack = [(start, iter(adjacency[start]))]
        while stack:
            node_id, targets = stack[-1]
            target = next(targets, None)
            if target is None:
                stack.pop()
                order.append(node_id)
                continue
            if target not in seen:
                seen.add(target)
                stack.append((target, iter(adjacency[target])))
    assigned: set[str] = set()
    for start in reversed(order):
        if start in assigned:
            continue
        component: list[str] = []
        stack = [start]
        assigned.add(start)
        while stack:
            node_id = stack.pop()
            component.append(node_id)
            for source in reverse[node_id]:
                if source not in assigned:
                    assigned.add(source)
                    stack.append(source)
        cyclic = len(component) > 1 or start in adjacency[start]
        if not cyclic:
            continue
        members = set(component)
        automatic = True
        for source in component:
            for target in adjacency[source]:
                if target in members:
                    edges = edge_by_pair.get((source, target), [])
                    if (source, target) in non_automatic_implicit:
                        automatic = False
                    elif (source, target) not in implicit_transitions and (
                        not edges or any(
                            e.expressions.exact or e.expressions.synonyms or e.expressions.patterns
                            or e.expressions.dtmf or e.guards
                            for e in edges
                        )
                    ):
                        automatic = False
        label = ", ".join(sorted(component)[:8])
        if len(component) > 8:
            label += f", … ({len(component)} nodes)"
        if automatic:
            if len(component) == 1 and graph.nodes[start].max_retries <= 0:
                errors.append(f"Unbounded self-loop at '{start}' with max_retries <= 0")
            else:
                errors.append(f"Unbounded automatic cycle across nodes [{label}]")
        else:
            warnings.append(f"Cycle detected across nodes [{label}]; verify retry limits")

    has_terminal = any(n.kind == "terminal" for n in graph.nodes.values())
    if not has_terminal:
        errors.append("Graph has no terminal node")

    # A terminal node, recovery endpoint, or successful transfer action is a valid completion.
    can_finish = {nid for nid, node in graph.nodes.items() if node.kind in ("terminal", "recovery")}
    can_finish.update(
        nid for nid, node in graph.nodes.items()
        if node.action_id in graph.actions and graph.actions[node.action_id].type == "transfer"
    )
    pending = list(can_finish)
    while pending:
        target = pending.pop()
        for source in reverse[target]:
            if source not in can_finish:
                can_finish.add(source)
                pending.append(source)
    for nid in sorted(reachable - can_finish):
        if graph.nodes[nid].kind != "recovery":
            errors.append(f"Node '{nid}' has no path to terminal or transfer completion")

    # There can be one implicit (empty-expression) fallback transition per node.
    fallback_edges: dict[str, list] = {}
    for edge in graph.edges:
        if not (edge.expressions.exact or edge.expressions.synonyms or edge.expressions.patterns or edge.expressions.dtmf or edge.guards):
            fallback_edges.setdefault(edge.from_node, []).append(edge)
    for nid, fallbacks in fallback_edges.items():
        if len(fallbacks) > 1:
            errors.append(f"Node '{nid}' has multiple fallback edges: {', '.join(e.id for e in fallbacks[:8])}")

    has_recovery = any(n.kind == "recovery" for n in graph.nodes.values())
    if not has_recovery:
        warnings.append("Graph has no recovery node")

    # Speech exacts are whole-utterance matches; synonyms are normalized phrase
    # containment matches. Keep these normalizers in step with engine.cpp.
    def norm_text(value: str) -> str:
        return " ".join(value.lower().split())

    def norm_match(value: str) -> str:
        # The engine maps punctuation to spaces and keeps alphanumerics.
        import re
        return " ".join(re.sub(r"[^a-z0-9\s]", " ", value.lower()).split())

    def contains_phrase(text: str, phrase: str) -> bool:
        return bool(phrase) and f" {phrase} " in f" {text} "

    grouped: dict[tuple[str, int], list] = {}
    for edge in graph.edges:
        grouped.setdefault((edge.from_node, edge.priority), []).append(edge)

    for (node_id, _priority), edges in grouped.items():
        for i, left in enumerate(edges):
            for right in edges[i + 1:]:
                # Existing exact collision wording is relied on by callers/tests.
                for ex_left in left.expressions.exact:
                    for ex_right in right.expressions.exact:
                        if norm_text(ex_left) == norm_text(ex_right):
                            errors.append(
                                f"Ambiguous exact expression '{ex_right}' at node '{node_id}' "
                                f"between edges '{left.id}' and '{right.id}'"
                            )
                left_syn = [norm_match(s) for s in left.expressions.synonyms if norm_match(s)]
                right_syn = [norm_match(s) for s in right.expressions.synonyms if norm_match(s)]
                for syn_left in left_syn:
                    for syn_right in right_syn:
                        if contains_phrase(syn_left, syn_right) or contains_phrase(syn_right, syn_left):
                            errors.append(
                                f"Ambiguous synonym expression '{syn_right}' at node '{node_id}' "
                                f"between edges '{left.id}' and '{right.id}'"
                            )
                for exact_edge, synonym_edge in ((left, right), (right, left)):
                    for ex in exact_edge.expressions.exact:
                        normalized_exact = norm_match(ex)
                        for syn in synonym_edge.expressions.synonyms:
                            normalized_syn = norm_match(syn)
                            if contains_phrase(normalized_exact, normalized_syn):
                                errors.append(
                                    f"Ambiguous exact/synonym expression '{ex}' at node '{node_id}' "
                                    f"between edges '{left.id}' and '{right.id}'"
                                )
                # DTMF input is trimmed, but otherwise compared literally.
                for d_left in left.expressions.dtmf:
                    for d_right in right.expressions.dtmf:
                        if d_left.strip() == d_right.strip():
                            errors.append(
                                f"Ambiguous DTMF '{d_right}' at node '{node_id}' "
                                f"between edges '{left.id}' and '{right.id}'"
                            )
                if left.expressions.patterns or right.expressions.patterns:
                    warnings.append(
                        f"Pattern overlap at node '{node_id}' between edges '{left.id}' and '{right.id}' "
                        "cannot be determined statically"
                    )

    return VerificationReport(passed=len(errors) == 0, errors=errors, warnings=warnings)


def simulate_with_core(
    graph: CompiledGraphIR,
    turns: List[Tuple[int, str]],
    action_success: bool = True,
    action_payload: str = "{}",
    lib_path: Optional[Path] = None,
) -> List[Tuple[int, str]]:
    """Simulate a conversation using libgclu_core shared library via ctypes."""
    lib = load_core_lib(lib_path)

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
        res = TurnResult()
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
