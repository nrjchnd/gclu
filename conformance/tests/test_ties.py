"""Deterministic routing when multiple edges share the winning priority."""
import ctypes
import json
import socket
import threading

from runner import ROOT, load_core_lib
from gclu_runtime import RuntimeConfig, TurnResult


def _graph(edges):
    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    graph["edges"] = [e for e in graph["edges"] if e["from"] != "n_greet"] + edges
    return graph


def _edge(to, priority=10, guards=None, **extra):
    result = {"id": f"tie-{priority}-{to}", "from": "n_greet", "to": to, "priority": priority,
              "extract_entities": ["party_size"]}
    if guards is not None:
        result["guards"] = guards
    result.update(extra)
    return result


def _run(graph, tmp_path, lib, config=None):
    path = tmp_path / "ties.gclu.json"
    path.write_text(json.dumps(graph))
    engine = lib.gclu_engine_create(ctypes.byref(config) if config else None)
    assert lib.gclu_engine_load_graph_file(engine, str(path).encode(), None) == 0
    session = lib.gclu_session_start(engine, graph["tenant_id"].encode(), graph["graph_id"].encode(), b"tie-test")
    result = TurnResult()
    try:
        assert lib.gclu_session_step(session, 2, b"session.start", ctypes.byref(result)) == 0
        assert lib.gclu_session_step(session, 0, b"5", ctypes.byref(result)) == 0
        return result.current_node_id.decode(), result.used_jepa_fallback, lib.gclu_session_get_entity(session, b"party_size")
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)


def test_same_priority_tie_is_order_independent_and_commits_no_entity(tmp_path):
    lib = load_core_lib()
    edges = [_edge("n_collect_party_size"), _edge("n_collect_time")]
    for ordered in (edges, list(reversed(edges))):
        node, used_jepa, party_size = _run(_graph(ordered), tmp_path, lib)
        assert node == "n_recover"
        assert used_jepa == 0
        assert party_size is None


def test_false_guard_is_not_a_tie_and_priority_selects_winner(tmp_path):
    lib = load_core_lib()
    graph = _graph([
        _edge("n_collect_time", priority=1, guards=["party_size == 6"]),
        _edge("n_collect_party_size", priority=10),
        _edge("n_collect_time", priority=20),
    ])
    node, used_jepa, party_size = _run(graph, tmp_path, lib)
    assert node == "n_collect_party_size"
    assert used_jepa == 0
    assert party_size == b"5"


def test_ambiguous_match_skips_jepa_inference(tmp_path):
    if not hasattr(socket, "AF_UNIX"):
        return
    lib = load_core_lib()
    sock_path = str(tmp_path / "jepa.sock")
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(sock_path)
    server.listen(1)
    server.settimeout(0.25)
    got_connection = []

    def accept_once():
        try:
            conn, _ = server.accept()
            got_connection.append(True)
            conn.close()
        except socket.timeout:
            pass

    listener = threading.Thread(target=accept_once)
    listener.start()
    try:
        cfg = RuntimeConfig(("unix://" + sock_path).encode(), 100, 0.72, 0.15)
        node, used_jepa, _ = _run(_graph([_edge("n_collect_party_size"), _edge("n_collect_time")]), tmp_path, lib, cfg)
    finally:
        listener.join()
        server.close()
    assert node == "n_recover"
    assert used_jepa == 0
    assert not got_connection
