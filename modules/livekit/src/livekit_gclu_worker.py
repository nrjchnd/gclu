from __future__ import annotations

import ctypes
from pathlib import Path
from typing import List, Tuple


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


def run_livekit_room_turns(lib_path: Path, graph_path: Path, tenant: str, graph_id: str, turns: List[Tuple[int, str]]) -> List[str]:
    lib = ctypes.CDLL(str(lib_path))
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

    eng = lib.gclu_engine_create(None)
    assert lib.gclu_engine_load_graph_file(eng, str(graph_path).encode("utf-8"), None) == 0
    sess = lib.gclu_session_start(eng, tenant.encode("utf-8"), graph_id.encode("utf-8"), b"lk-room-1")
    visited: List[str] = []
    res = _TurnResult()
    try:
        for kind, text in turns:
            assert lib.gclu_session_step(sess, kind, text.encode("utf-8"), ctypes.byref(res)) == 0
            visited.append(res.current_node_id.decode("utf-8"))
            if res.outcome == 1:
                assert lib.gclu_session_action_result(sess, 1, b"{}", ctypes.byref(res)) == 0
                visited.append(res.current_node_id.decode("utf-8"))
        return visited
    finally:
        lib.gclu_session_end(sess)
        lib.gclu_engine_destroy(eng)
