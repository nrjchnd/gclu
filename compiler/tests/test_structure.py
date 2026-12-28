from gclu_compiler.models.graph_ir import CompiledGraphIR
from gclu_compiler.stages.s5_verify import verify_graph_static


def make_graph(nodes, edges, entry="start", actions=None):
    return CompiledGraphIR.model_validate({
        "graph_id": "structure",
        "revision": "1",
        "tenant_id": "test",
        "entry_node": entry,
        "actions": actions or {},
        "nodes": nodes,
        "edges": edges,
    })


def test_automatic_cycle_is_rejected_with_bounded_component_diagnostic():
    graph = make_graph(
        {"start": {"kind": "entry"}, "a": {"kind": "decision"}, "done": {"kind": "terminal"}},
        [
            {"id": "to_a", "from": "start", "to": "a", "expressions": {"exact": ["go"]}},
            {"id": "a_b", "from": "a", "to": "done", "guards": ["x == true"]},
            {"id": "b_a", "from": "a", "to": "a"},
        ],
    )
    report = verify_graph_static(graph)
    assert any("Unbounded automatic cycle" in error for error in report.errors)


def test_subgraph_reference_and_automatic_recursion_are_checked():
    graph = make_graph(
        {"start": {"kind": "entry"}, "call": {"kind": "subgraph", "subgraph_id": "missing"}, "done": {"kind": "terminal"}},
        [{"id": "go", "from": "start", "to": "call", "expressions": {"exact": ["go"]}}],
    )
    report = verify_graph_static(graph)
    assert any("unknown subgraph 'missing'" in error for error in report.errors)

    recursive = make_graph(
        {"start": {"kind": "entry"}, "call": {"kind": "subgraph", "subgraph_id": "call"}, "done": {"kind": "terminal"}},
        [{"id": "go", "from": "start", "to": "call", "expressions": {"exact": ["go"]}}],
    )
    assert any("Unbounded automatic cycle" in error for error in verify_graph_static(recursive).errors)


def test_fallback_uniqueness_ignores_guarded_action_result_routes():
    graph = make_graph(
        {
            "start": {"kind": "entry"}, "work": {"kind": "action", "action_id": "act"},
            "done": {"kind": "terminal"}, "recover": {"kind": "recovery"},
        },
        [
            {"id": "go", "from": "start", "to": "work", "expressions": {"exact": ["go"]}},
            {"id": "ok", "from": "work", "to": "done", "guards": ["action_success == true"]},
            {"id": "fail", "from": "work", "to": "recover", "guards": ["action_success == false"]},
            {"id": "fallback1", "from": "start", "to": "recover"},
            {"id": "fallback2", "from": "start", "to": "recover"},
        ],
        actions={"act": {"type": "internal"}},
    )
    report = verify_graph_static(graph)
    assert any("multiple fallback edges" in error for error in report.errors)
    assert not any("no path to terminal or transfer completion" in error for error in report.errors)


def test_transfer_action_counts_as_a_completion_path():
    graph = make_graph(
        {"start": {"kind": "entry"}, "transfer": {"kind": "action", "action_id": "handoff"}},
        [{"id": "go", "from": "start", "to": "transfer", "expressions": {"exact": ["host"]}}],
        actions={"handoff": {"type": "transfer"}},
    )
    report = verify_graph_static(graph)
    assert not any("no path to terminal or transfer completion" in error for error in report.errors)


def test_implicit_subgraph_return_cycle_and_recovery_completion():
    cycle_graph = make_graph(
        {
            "start": {"kind": "entry"},
            "call": {"kind": "subgraph", "subgraph_id": "sub_entry"},
            "sub_entry": {"kind": "terminal"},
            "done": {"kind": "terminal"},
        },
        [
            {"id": "go", "from": "start", "to": "call", "expressions": {"exact": ["go"]}},
            {"id": "loop", "from": "call", "to": "call"},
        ],
    )
    report = verify_graph_static(cycle_graph)
    assert any("Unbounded automatic cycle" in error for error in report.errors)

    dead_recovery = make_graph(
        {
            "start": {"kind": "entry"},
            "mid": {"kind": "collect"},
            "done": {"kind": "terminal"},
        },
        [
            {"id": "go", "from": "start", "to": "done", "expressions": {"exact": ["go"]}},
            {"id": "to_mid", "from": "start", "to": "mid", "expressions": {"exact": ["mid"]}},
        ],
    )
    rec_report = verify_graph_static(dead_recovery)
    assert any("mid" in error and "no path to terminal or transfer completion" in error for error in rec_report.errors)
