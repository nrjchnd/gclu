"""Native transition checks share guards, captures, and action requirements."""
import ctypes
import json
import socket
import threading

from runner import ROOT, load_core_lib
from gclu_runtime import RuntimeConfig, TurnResult


def _base_graph():
    return {
        "spec_version": "0.3", "graph_id": "transition-check", "revision": "1",
        "tenant_id": "test", "entry_node": "start",
        "entities": {"code": {"type": "string", "pattern": "^[0-9]{2}$"}},
        "actions": {"lookup": {"type": "http_api", "required_entities": ["code"]}},
        "nodes": {
            "start": {"kind": "collect"}, "action": {"kind": "action", "action_id": "lookup"},
            "done": {"kind": "terminal"}, "recover": {"kind": "recovery"}
        }, "edges": []
    }


def _run(tmp_path, graph, turns, config=None):
    path = tmp_path / "transition.gclu.json"
    path.write_text(json.dumps(graph))
    lib = load_core_lib()
    engine = lib.gclu_engine_create(ctypes.byref(config) if config else None)
    assert lib.gclu_engine_load_graph_file(engine, str(path).encode(), None) == 0
    session = lib.gclu_session_start(engine, b"test", b"transition-check", b"transition")
    result = TurnResult()
    try:
        for kind, payload in turns:
            assert lib.gclu_session_step(session, kind, payload, ctypes.byref(result)) == 0
        return result.current_node_id.decode(), session, engine, result, lib
    except Exception:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)
        raise


def test_all_guards_apply_before_direct_transition(tmp_path):
    graph = _base_graph()
    graph["edges"] = [{"id": "go", "from": "start", "to": "action", "extract_entities": ["code"],
                       "guards": ["entity_present('code')", "code == '12'"]}]
    node, session, engine, _, lib = _run(tmp_path, graph, [(2, b"session.start"), (0, b"13")])
    try:
        assert node == "start"
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)


def test_action_result_transition_checks_every_guard(tmp_path):
    graph = _base_graph()
    graph["nodes"]["start"] = {"kind": "action", "action_id": "lookup"}
    graph["edges"] = [{"id": "done", "from": "start", "to": "done",
                       "guards": ["action_success == true", "code == '12'"]}]
    node, session, engine, result, lib = _run(tmp_path, graph, [(2, b"session.start")])
    try:
        assert lib.gclu_session_action_result(session, 1, b"{}", ctypes.byref(result)) == -1
        assert result.current_node_id.decode() == "start"
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)


def test_prediction_does_not_offer_edge_that_needs_capture(tmp_path):
    if not hasattr(socket, "AF_UNIX"):
        return
    graph = _base_graph()
    graph["edges"] = [{"id": "capture", "from": "start", "to": "action", "extract_entities": ["code"]}]
    sock_path = str(tmp_path / "predict.sock")
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(sock_path)
    server.listen(1)
    server.settimeout(0.2)
    received = []

    def accept_once():
        try:
            conn, _ = server.accept()
            received.append(True)
            conn.close()
        except socket.timeout:
            pass

    listener = threading.Thread(target=accept_once)
    listener.start()
    try:
        cfg = RuntimeConfig(("unix://" + sock_path).encode(), 100, 0.72, 0.15)
        node, session, engine, _, lib = _run(tmp_path, graph, [(2, b"session.start"), (0, b"hello")], cfg)
    finally:
        listener.join()
        server.close()
    try:
        assert node == "start"
        assert not received
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)


def test_identical_invalid_transition_fails_on_all_four_paths(tmp_path):
    """The same invalid transition (second guard fails) is rejected on direct, return, action, and predicted paths."""
    lib = load_core_lib()
    invalid_guards = ["entity_present('code')", "code == '12'"]

    # 1. Direct path
    direct_graph = _base_graph()
    direct_graph["edges"] = [
        {"id": "go", "from": "start", "to": "action", "extract_entities": ["code"], "guards": invalid_guards}
    ]
    node, session, engine, _, _ = _run(tmp_path, direct_graph, [(2, b"session.start"), (0, b"13")])
    try:
        assert node == "start"
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)

    # 2. Subgraph return path
    return_graph = _base_graph()
    return_graph["nodes"]["start"] = {"kind": "subgraph", "subgraph_id": "sub_entry"}
    return_graph["nodes"]["sub_entry"] = {"kind": "collect"}
    return_graph["nodes"]["sub_done"] = {"kind": "terminal"}
    return_graph["edges"] = [
        {"id": "sub_cap", "from": "sub_entry", "to": "sub_done", "extract_entities": ["code"]},
        {"id": "sub_ret", "from": "start", "to": "action", "guards": invalid_guards},
    ]
    node, session, engine, _, _ = _run(tmp_path, return_graph, [(2, b"session.start"), (0, b"13")])
    try:
        assert node == "sub_done"
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)

    # 3. Action result path
    action_graph = _base_graph()
    action_graph["nodes"]["start"] = {"kind": "action", "action_id": "lookup"}
    action_graph["edges"] = [
        {"id": "act_next", "from": "start", "to": "done", "guards": invalid_guards}
    ]
    node, session, engine, result, _ = _run(tmp_path, action_graph, [(2, b"session.start")])
    try:
        assert lib.gclu_session_action_result(session, 1, b"{}", ctypes.byref(result)) == -1
        assert result.current_node_id.decode() == "start"
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)

    # 4. Predicted path (when entity is already '13' so second guard fails)
    if not hasattr(socket, "AF_UNIX"):
        return
    pred_graph = _base_graph()
    pred_graph["edges"] = [
        {"id": "set_code", "from": "start", "to": "start", "extract_entities": ["code"]},
        {"id": "pred_go", "from": "start", "to": "action", "guards": invalid_guards},
    ]
    sock_path = str(tmp_path / "predict_all4.sock")
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(sock_path)
    server.listen(1)
    server.settimeout(0.2)
    received = []

    def accept_once():
        try:
            conn, _ = server.accept()
            received.append(True)
            conn.close()
        except socket.timeout:
            pass

    listener = threading.Thread(target=accept_once)
    listener.start()
    try:
        cfg = RuntimeConfig(("unix://" + sock_path).encode(), 100, 0.72, 0.15)
        node, session, engine, _, _ = _run(tmp_path, pred_graph, [(2, b"session.start"), (0, b"13"), (0, b"hello")], cfg)
    finally:
        listener.join()
        server.close()
    try:
        assert node == "start"
        assert not received
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)
