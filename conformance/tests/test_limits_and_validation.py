"""Tests for runtime limits, event/input validation, ABI error codes, and deterministic replay (B13, B16, B18, B19, B20)."""
import ctypes
import json

from runner import ROOT, load_core_lib, run_golden_conversation
from gclu_runtime import TurnResult


def _load(lib, tmp_path, graph):
    path = tmp_path / "limits.gclu.json"
    path.write_text(json.dumps(graph), encoding="utf-8")
    engine = lib.gclu_engine_create(None)
    rc = lib.gclu_engine_load_graph_file(engine, str(path).encode(), None)
    assert rc == 0
    session = lib.gclu_session_start(engine, graph["tenant_id"].encode(), graph["graph_id"].encode(), b"lim")
    assert session
    return engine, session


def test_interruption_resume_and_terminal_input_b13(tmp_path):
    lib = load_core_lib()
    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    engine, session = _load(lib, tmp_path, graph)
    res = TurnResult()
    try:
        assert lib.gclu_session_step(session, 2, b"session.start", ctypes.byref(res)) == 0
        assert res.current_node_id.decode() == "n_greet"
        assert lib.gclu_session_step(session, 0, b"book", ctypes.byref(res)) == 0
        assert res.current_node_id.decode() == "n_collect_party_size"
        # Interruption & resume preserve node and retry state.
        assert lib.gclu_session_step(session, 2, b"barge_in", ctypes.byref(res)) == 0
        assert res.current_node_id.decode() == "n_collect_party_size"
        assert lib.gclu_session_step(session, 2, b"session.resume", ctypes.byref(res)) == 0
        assert res.current_node_id.decode() == "n_collect_party_size"
        # Reach terminal and send extra input: must remain terminal, never jump to recovery.
        assert lib.gclu_session_step(session, 0, b"four", ctypes.byref(res)) == 0
        assert lib.gclu_session_step(session, 0, b"six pm", ctypes.byref(res)) == 0
        assert lib.gclu_session_step(session, 0, b"yes", ctypes.byref(res)) == 0
        assert lib.gclu_session_action_result(session, 1, b'{"booking_ref":"B1"}', ctypes.byref(res)) == 0
        assert res.current_node_id.decode() == "n_done"
        assert lib.gclu_session_step(session, 0, b"hello again", ctypes.byref(res)) == 0
        assert res.current_node_id.decode() == "n_done"
        assert res.outcome == 3
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)


def test_unknown_event_invalid_kind_and_oversized_input_leave_state_unchanged_b20(tmp_path):
    lib = load_core_lib()
    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    engine, session = _load(lib, tmp_path, graph)
    res = TurnResult()
    try:
        assert lib.gclu_session_step(session, 2, b"session.start", ctypes.byref(res)) == 0
        assert lib.gclu_session_step(session, 0, b"book", ctypes.byref(res)) == 0
        assert res.current_node_id.decode() == "n_collect_party_size"

        # Unknown event
        assert lib.gclu_session_step(session, 2, b"unknown.event", ctypes.byref(res)) == -1
        # Invalid input kind
        assert lib.gclu_session_step(session, 99, b"four", ctypes.byref(res)) == -1
        # Oversized turn (> 4096 bytes)
        assert lib.gclu_session_step(session, 0, b"a" * 5000, ctypes.byref(res)) == -1

        # State is unchanged (still at n_collect_party_size, retries not exhausted)
        assert lib.gclu_session_step(session, 2, b"session.resume", ctypes.byref(res)) == 0
        assert res.current_node_id.decode() == "n_collect_party_size"
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)


def test_runtime_stack_and_turn_limits_b16(tmp_path):
    lib = load_core_lib()
    # Build a 17-deep subgraph chain to trigger stack limit -> recovery
    nodes = {"recover": {"kind": "recovery", "prompt": "recovered"}, "done": {"kind": "terminal"}}
    for i in range(18):
        nodes[f"s{i}"] = {"kind": "subgraph", "subgraph_id": f"s{i+1}" if i < 17 else "done"}
    graph = {
        "spec_version": "0.3",
        "graph_id": "stack-limit",
        "revision": "1",
        "tenant_id": "test",
        "entry_node": "s0",
        "nodes": nodes,
        "edges": [],
    }
    engine, session = _load(lib, tmp_path, graph)
    res = TurnResult()
    try:
        assert lib.gclu_session_step(session, 2, b"session.start", ctypes.byref(res)) == 0
        assert res.current_node_id.decode() == "recover"
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)

    # Total turn limit (200 turns succeed, 201st routes to recovery)
    turn_graph = {
        "spec_version": "0.3",
        "graph_id": "turn-limit",
        "revision": "1",
        "tenant_id": "test",
        "entry_node": "loop",
        "nodes": {
            "loop": {"kind": "collect", "max_retries": 500},
            "recover": {"kind": "recovery", "prompt": "limit"},
            "done": {"kind": "terminal"},
        },
        "edges": [
            {"id": "e_self", "from": "loop", "to": "loop", "expressions": {"exact": ["ping"]}},
            {"id": "e_done", "from": "loop", "to": "done", "expressions": {"exact": ["done"]}},
        ],
    }
    engine, session = _load(lib, tmp_path, turn_graph)
    try:
        assert lib.gclu_session_step(session, 2, b"session.start", ctypes.byref(res)) == 0
        for _ in range(200):
            assert lib.gclu_session_step(session, 0, b"ping", ctypes.byref(res)) == 0
            assert res.current_node_id.decode() == "loop"
        assert lib.gclu_session_step(session, 0, b"ping", ctypes.byref(res)) == 0
        assert res.current_node_id.decode() == "recover"
    finally:
        lib.gclu_session_end(session)
        lib.gclu_engine_destroy(engine)


def test_abi_error_codes_b18(tmp_path):
    lib = load_core_lib()
    engine = lib.gclu_engine_create(None)
    try:
        assert lib.gclu_engine_load_graph_memory(engine, b"", 0, None) == -1
        assert lib.gclu_engine_load_graph_memory(engine, b"{bad", 4, None) == -3
        assert lib.gclu_engine_load_graph_memory(engine, b"{}", 2, b"0" * 64) == -2
        assert lib.gclu_session_start(None, b"t", b"g", b"c") is None
    finally:
        lib.gclu_engine_destroy(engine)


def test_deterministic_replay_b19():
    lib = load_core_lib()
    manifest = json.loads((ROOT / "conformance/fixtures/manifest.json").read_text())
    golden = [
        v["file"] for v in manifest["fixtures"].values()
        if v.get("category") == "golden" and v.get("file") != "revision-pinning.json"
    ][:3]
    for fname in golden:
        fixture = json.loads((ROOT / "conformance/fixtures/golden" / fname).read_text())
        r1 = run_golden_conversation(lib, fixture)
        r2 = run_golden_conversation(lib, fixture)
        assert r1 == r2 and r1.passed
