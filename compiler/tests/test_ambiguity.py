from gclu_compiler.models.graph_ir import CompiledGraphIR
from gclu_compiler.stages.s5_verify import verify_graph_static


def graph_with_edges(edges):
    return CompiledGraphIR.model_validate({
        "graph_id": "ambiguity",
        "revision": "1",
        "tenant_id": "test",
        "entry_node": "start",
        "nodes": {
            "start": {"kind": "entry"},
            "done": {"kind": "terminal"},
            "other": {"kind": "terminal"},
        },
        "edges": edges,
    })


def test_normalized_synonym_collisions_are_errors_but_self_duplicates_are_ignored():
    graph = graph_with_edges([
        {"id": "a", "from": "start", "to": "done", "priority": 10,
         "expressions": {"synonyms": ["Book   a table!"]}},
        {"id": "b", "from": "start", "to": "other", "priority": 10,
         "expressions": {"synonyms": ["book a table"]}},
        {"id": "c", "from": "start", "to": "other", "priority": 11,
         "expressions": {"synonyms": ["book a table"]}},
    ])
    report = verify_graph_static(graph)
    assert any("Ambiguous synonym expression" in error for error in report.errors)
    assert len([error for error in report.errors if "Ambiguous synonym expression" in error]) == 1


def test_exact_synonym_and_dtmf_collisions_are_errors():
    graph = graph_with_edges([
        {"id": "a", "from": "start", "to": "done", "priority": 10,
         "expressions": {"exact": ["Call, please"], "dtmf": [" 1 "]}},
        {"id": "b", "from": "start", "to": "other", "priority": 10,
         "expressions": {"synonyms": ["call please"], "dtmf": ["1"]}},
    ])
    report = verify_graph_static(graph)
    assert any("Ambiguous exact/synonym expression" in error for error in report.errors)
    assert any("Ambiguous DTMF '1'" in error for error in report.errors)


def test_patterns_report_unresolved_overlap_as_warning():
    graph = graph_with_edges([
        {"id": "a", "from": "start", "to": "done", "priority": 10,
         "expressions": {"patterns": [r"^yes$"]}},
        {"id": "b", "from": "start", "to": "other", "priority": 10,
         "expressions": {"exact": ["yes"]}},
    ])
    report = verify_graph_static(graph)
    assert any("Pattern overlap" in warning for warning in report.warnings)


def test_exact_normalization_retains_existing_error_substring():
    graph = graph_with_edges([
        {"id": "a", "from": "start", "to": "done", "expressions": {"exact": ["Book"]}},
        {"id": "b", "from": "start", "to": "other", "expressions": {"exact": [" book "]}},
    ])
    report = verify_graph_static(graph)
    assert any("Ambiguous exact expression ' book '" in error for error in report.errors)
