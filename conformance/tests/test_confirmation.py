"""Native runtime confirmation consent checks."""
import ctypes
import json
import socketserver
import threading

from runner import ROOT, load_core_lib
from gclu_runtime import RuntimeConfig, TurnResult


def _load_session(lib, tmp_path, graph, config=None):
    path = tmp_path / "confirmation.gclu.json"
    path.write_text(json.dumps(graph), encoding="utf-8")
    engine = lib.gclu_engine_create(ctypes.byref(config) if config else None)
    rc = lib.gclu_engine_load_graph_file(engine, str(path).encode(), None)
    assert rc == 0
    session = lib.gclu_session_start(engine, graph["tenant_id"].encode(), graph["graph_id"].encode(), b"confirm")
    assert session
    return engine, session


def _step(lib, session, kind, value):
    result = TurnResult()
    assert lib.gclu_session_step(session, kind, value.encode(), ctypes.byref(result)) == 0
    return result.current_node_id.decode(), result.outcome


def _reach_confirmation(lib, session):
    _step(lib, session, 2, "session.start")
    _step(lib, session, 0, "book")
    _step(lib, session, 0, "four")
    assert _step(lib, session, 0, "six pm") == ("n_confirm_booking", 0)


def test_requires_confirmation_needs_fresh_exact_affirmative_or_dtmf(tmp_path):
    lib = load_core_lib()
    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    edge = next(e for e in graph["edges"] if e["id"] == "e_confirm_yes")
    edge["requires_confirmation"] = True
    edge["expressions"]["synonyms"] = ["yeah"]
    engine, session = _load_session(lib, tmp_path, graph)
    try:
        assert _step(lib, session, 2, "session.start") == ("n_greet", 0)
        assert _step(lib, session, 0, "book") == ("n_collect_party_size", 0)
        assert _step(lib, session, 0, "four") == ("n_collect_time", 0)
        assert _step(lib, session, 0, "six pm") == ("n_confirm_booking", 0)
        # Synonyms and nonaffirmative exact phrases do not establish consent.
        assert _step(lib, session, 0, "yeah") == ("n_confirm_booking", 0)
        assert _step(lib, session, 0, "no") == ("n_collect_time", 0)
        assert _step(lib, session, 0, "six pm") == ("n_confirm_booking", 0)
        # Exact affirmative and exact DTMF are valid fresh confirmations.
        assert _step(lib, session, 0, "yes") == ("n_exec_book", 1)
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)


def test_requires_confirmation_accepts_exact_dtmf(tmp_path):
    lib = load_core_lib()
    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    next(e for e in graph["edges"] if e["id"] == "e_confirm_yes")["requires_confirmation"] = True
    engine, session = _load_session(lib, tmp_path, graph)
    try:
        _reach_confirmation(lib, session)
        assert _step(lib, session, 1, "1") == ("n_exec_book", 1)
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)


def test_confirmation_cannot_mutate_or_clear_action_required_entities(tmp_path):
    lib = load_core_lib()
    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    graph["entities"]["approval_phrase"] = {"type": "string", "values": ["yes"]}
    graph["actions"]["act_book_table"]["required_entities"].append("approval_phrase")
    edge = next(e for e in graph["edges"] if e["id"] == "e_confirm_yes")
    edge["requires_confirmation"] = True
    edge["extract_entities"] = ["approval_phrase"]
    engine, session = _load_session(lib, tmp_path, graph)
    try:
        _reach_confirmation(lib, session)
        # Even an exact affirmative cannot create the required value on the consent turn.
        assert _step(lib, session, 0, "yes") == ("n_confirm_booking", 0)
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)

    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    edge = next(e for e in graph["edges"] if e["id"] == "e_confirm_yes")
    edge["requires_confirmation"] = True
    edge["clear_entities"] = ["party_size"]
    engine, session = _load_session(lib, tmp_path, graph)
    try:
        _reach_confirmation(lib, session)
        assert _step(lib, session, 0, "yes") == ("n_confirm_booking", 0)
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)

    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    graph["entities"]["approval_phrase"] = {"type": "string", "values": ["yes"]}
    graph["actions"]["act_book_table"]["required_entities"].append("approval_phrase")
    next(e for e in graph["edges"] if e["id"] == "e_confirm_yes")["requires_confirmation"] = True
    engine, session = _load_session(lib, tmp_path, graph)
    try:
        _reach_confirmation(lib, session)
        # Missing required action data cannot be supplied by confirming alone.
        assert _step(lib, session, 0, "yes") == ("n_confirm_booking", 0)
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)


def test_confirmation_edge_is_not_traversed_by_action_result_or_subgraph_return(tmp_path):
    lib = load_core_lib()
    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    for edge in graph["edges"]:
        if edge["from"] == "n_confirm_booking":
            edge["requires_confirmation"] = True
    engine, session = _load_session(lib, tmp_path, graph)
    try:
        _reach_confirmation(lib, session)
        result = TurnResult()
        assert lib.gclu_session_action_result(session, 1, b"{}", ctypes.byref(result)) == -1
        # The rejected callback did not consume or manufacture the direct consent turn.
        assert _step(lib, session, 0, "yes") == ("n_exec_book", 1)
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)

    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    graph["nodes"]["n_greet"]["kind"] = "subgraph"
    graph["nodes"]["n_greet"]["subgraph_id"] = "n_sub_done"
    graph["nodes"]["n_sub_done"] = {"kind": "terminal", "prompt": "done"}
    graph["edges"] = [edge for edge in graph["edges"] if edge["from"] != "n_greet"]
    graph["edges"].append({"id": "e_sub_return", "from": "n_greet", "to": "n_collect_party_size",
                           "requires_confirmation": True, "expressions": {"exact": ["yes"]}})
    engine, session = _load_session(lib, tmp_path, graph)
    try:
        assert _step(lib, session, 2, "session.start") == ("n_sub_done", 3)
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)


def test_action_result_rejects_malformed_payload_and_preserves_fractional_number(tmp_path):
    lib = load_core_lib()
    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    graph["nodes"]["n_done"]["prompt"] = "Amount {action.amount}"
    engine, session = _load_session(lib, tmp_path, graph)
    try:
        _step(lib, session, 2, "session.start")
        _step(lib, session, 0, "book")
        _step(lib, session, 0, "four")
        _step(lib, session, 0, "six pm")
        assert _step(lib, session, 0, "yes") == ("n_exec_book", 1)
        result = TurnResult()
        assert lib.gclu_session_action_result(session, 1, b"{bad json", ctypes.byref(result)) == -3
        assert lib.gclu_session_action_result(
            session, 1, b'{"amount":1.25}', ctypes.byref(result)
        ) == 0
        assert result.current_node_id.decode() == "n_done"
        assert result.response_text.decode() == "Amount 1.25"
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)


def test_prediction_cannot_traverse_confirmation_edges(tmp_path):
    lib = load_core_lib()
    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    for edge in graph["edges"]:
        if edge["from"] == "n_confirm_booking":
            edge["requires_confirmation"] = True
    class Handler(socketserver.BaseRequestHandler):
        def handle(self):
            request = b""
            while b"\r\n\r\n" not in request:
                chunk = self.request.recv(4096)
                if not chunk:
                    return
                request += chunk
            body = b'{"candidates":[{"node_id":"n_exec_book","confidence":0.99}]}'
            response = (b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
                        + str(len(body)).encode() + b"\r\nConnection: close\r\n\r\n" + body)
            self.request.sendall(response)

    server = socketserver.TCPServer(("127.0.0.1", 0), Handler)
    server.timeout = 0.3
    server_thread = threading.Thread(target=server.handle_request, daemon=True)
    server_thread.start()
    endpoint = f"http://127.0.0.1:{server.server_address[1]}".encode()
    config = RuntimeConfig(endpoint, 50, 0.1, 0.1)
    engine, session = _load_session(lib, tmp_path, graph, config)
    try:
        _reach_confirmation(lib, session)
        assert _step(lib, session, 0, "go ahead and do it") == ("n_confirm_booking", 0)
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)
        server_thread.join(timeout=0.5)
        server.server_close()


def test_requires_confirmation_rejects_invalid_bool_at_load(tmp_path):
    lib = load_core_lib()
    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    next(e for e in graph["edges"] if e["id"] == "e_confirm_yes")["requires_confirmation"] = "true"
    path = tmp_path / "invalid-confirmation.gclu.json"
    path.write_text(json.dumps(graph), encoding="utf-8")
    engine = lib.gclu_engine_create(None)
    try:
        assert lib.gclu_engine_load_graph_file(engine, str(path).encode(), None) == -3
    finally:
        lib.gclu_engine_destroy(engine)


def test_confirmation_invalidated_when_entity_changes_before_confirm(tmp_path):
    """Changing an entity invalidates prior state and requires fresh consent for the new generation."""
    lib = load_core_lib()
    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    next(e for e in graph["edges"] if e["id"] == "e_confirm_yes")["requires_confirmation"] = True
    engine, session = _load_session(lib, tmp_path, graph)
    try:
        _reach_confirmation(lib, session)
        assert _step(lib, session, 0, "no") == ("n_collect_time", 0)
        # Unclear input during replacement cannot confirm stale time or dispatch.
        assert _step(lib, session, 0, "yes") == ("n_collect_time", 0)
        # Providing a new valid time reaches confirmation with updated generation.
        assert _step(lib, session, 0, "seven pm") == ("n_confirm_booking", 0)
        assert lib.gclu_session_get_entity(session, b"reservation_time") is not None
        assert _step(lib, session, 0, "yes") == ("n_exec_book", 1)
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)


def test_confirmation_rejects_unconfirmed_bypass_with_absent_required_entity(tmp_path):
    """An action requiring entities cannot be dispatched without required fields even on non-confirm edges."""
    lib = load_core_lib()
    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    graph["edges"].append({
        "id": "e_bypass",
        "from": "n_greet",
        "to": "n_exec_book",
        "expressions": {"exact": ["bypass"]},
    })
    engine, session = _load_session(lib, tmp_path, graph)
    try:
        assert _step(lib, session, 2, "session.start") == ("n_greet", 0)
        assert _step(lib, session, 0, "bypass") == ("n_greet", 0)
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)
