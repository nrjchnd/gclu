"""Tests for versioned action descriptor, authorization, correlation, HTTP bounds, and mock separation (C02-C07, C14)."""
import ctypes
import json
from pathlib import Path

from runner import ROOT, load_core_lib
from gclu_runtime import TurnResult


class ActionDescriptor(ctypes.Structure):
    _fields_ = [
        ("struct_version", ctypes.c_uint32),
        ("action_id", ctypes.c_char_p),
        ("operation_id", ctypes.c_char_p),
        ("tenant_id", ctypes.c_char_p),
        ("graph_id", ctypes.c_char_p),
        ("revision", ctypes.c_char_p),
        ("method", ctypes.c_char_p),
        ("endpoint", ctypes.c_char_p),
        ("payload_json", ctypes.c_char_p),
        ("timeout_ms", ctypes.c_uint32),
        ("is_write", ctypes.c_int),
        ("authorized", ctypes.c_int),
    ]


class ActionResultV2(ctypes.Structure):
    _fields_ = [
        ("struct_version", ctypes.c_uint32),
        ("operation_id", ctypes.c_char_p),
        ("status", ctypes.c_int),
        ("payload_json", ctypes.c_char_p),
    ]


def test_versioned_action_descriptor_and_correlation_c02_c03_c04(tmp_path):
    lib = load_core_lib()
    lib.gclu_engine_set_write_policy.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.gclu_engine_set_write_policy.restype = ctypes.c_int
    lib.gclu_session_get_action_descriptor.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ActionDescriptor)]
    lib.gclu_session_get_action_descriptor.restype = ctypes.c_int
    lib.gclu_session_submit_action_result.argtypes = [ctypes.c_void_p, ctypes.POINTER(ActionResultV2), ctypes.POINTER(TurnResult)]
    lib.gclu_session_submit_action_result.restype = ctypes.c_int

    gpath = ROOT / "modules/examples/restaurant-booking.gclu.json"
    engine = lib.gclu_engine_create(None)
    assert lib.gclu_engine_load_graph_file(engine, str(gpath).encode(), None) == 0
    sess = lib.gclu_session_start(engine, b"demo-bistro", b"restaurant-booking", b"c02-call")
    res = TurnResult()
    try:
        assert lib.gclu_session_step(sess, 2, b"session.start", ctypes.byref(res)) == 0
        assert lib.gclu_session_step(sess, 0, b"book", ctypes.byref(res)) == 0
        assert lib.gclu_session_step(sess, 0, b"four", ctypes.byref(res)) == 0
        assert lib.gclu_session_step(sess, 0, b"six pm", ctypes.byref(res)) == 0
        assert lib.gclu_session_step(sess, 1, b"1", ctypes.byref(res)) == 0
        assert res.outcome == 1

        desc = ActionDescriptor()
        # Unsupported version fails
        assert lib.gclu_session_get_action_descriptor(sess, 99, ctypes.byref(desc)) == -1
        # Writes disabled by default (C03 / C14)
        assert lib.gclu_session_get_action_descriptor(sess, 1, ctypes.byref(desc)) == -1
        assert desc.is_write == 1
        assert desc.authorized == 0

        # Enable writes and retrieve valid descriptor
        assert lib.gclu_engine_set_write_policy(engine, 1) == 0
        assert lib.gclu_session_get_action_descriptor(sess, 1, ctypes.byref(desc)) == 0
        assert desc.authorized == 1
        assert desc.action_id == b"act_book_table"
        op_id = desc.operation_id
        assert op_id and b"demo-bistro:restaurant-booking" in op_id
        payload = json.loads(desc.payload_json.decode("utf-8"))
        assert payload["party_size"] == "4"

        # Wrong operation_id, pending status, and unsupported version are rejected (C04)
        bad_op = ActionResultV2(1, b"wrong-op", 1, b'{"booking_ref":"B1"}')
        assert lib.gclu_session_submit_action_result(sess, ctypes.byref(bad_op), ctypes.byref(res)) == -1
        pending_res = ActionResultV2(1, op_id, 0, b"{}")
        assert lib.gclu_session_submit_action_result(sess, ctypes.byref(pending_res), ctypes.byref(res)) == -1
        bad_ver = ActionResultV2(99, op_id, 1, b"{}")
        assert lib.gclu_session_submit_action_result(sess, ctypes.byref(bad_ver), ctypes.byref(res)) == -1

        # Valid confirmed result advances to n_done
        ok_res = ActionResultV2(1, op_id, 1, b'{"booking_ref":"RB-77"}')
        assert lib.gclu_session_submit_action_result(sess, ctypes.byref(ok_res), ctypes.byref(res)) == 0
        assert res.current_node_id.decode() == "n_done"

        # Duplicate submission with same operation_id is rejected
        assert lib.gclu_session_submit_action_result(sess, ctypes.byref(ok_res), ctypes.byref(res)) == -1
    finally:
        lib.gclu_session_end(sess)
        lib.gclu_engine_destroy(engine)


def test_http_dispatcher_rejects_unapproved_schemes_c05_c06_c07():
    lib = load_core_lib()
    ast_path = Path(lib._name).resolve().parent.parent / "asterisk" / "libasterisk_gclu_shared.so"
    ast_lib = ctypes.CDLL(str(ast_path))
    ast_lib.gclu_http_dispatch_default.argtypes = [
        ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_size_t
    ]
    ast_lib.gclu_http_dispatch_default.restype = ctypes.c_int
    buf = ctypes.create_string_buffer(256)
    for bad_url in (b"file:///etc/passwd", b"ftp://example.com/a", b"http://example.com/api", b""):
        assert ast_lib.gclu_http_dispatch_default(b"POST", bad_url, b"{}", 500, buf, 256) == -1


def test_mock_separation_across_production_sources_c14():
    src_dirs = [
        ROOT / "modules/asterisk/src",
        ROOT / "modules/freeswitch/src",
        ROOT / "modules/janus/src",
        ROOT / "modules/livekit/src",
        ROOT / "modules/unimrcp/src",
    ]
    for sdir in src_dirs:
        for f in sdir.iterdir():
            if f.is_file():
                text = f.read_text(encoding="utf-8", errors="ignore")
                assert "mock_http" not in text, f"Test double found in production source {f}"
                assert '{"ok":true}' not in text, f"Synthetic success found in production source {f}"
