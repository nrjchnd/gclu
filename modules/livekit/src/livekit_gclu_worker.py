from __future__ import annotations

import ctypes
import json
import sys
import tempfile
from pathlib import Path
from typing import Callable, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))
from gclu_config_resolver import (
    CallContext,
    resolve_from_flat_file,
    resolve_from_http,
    resolve_from_sqlite_db,
)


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


def run_livekit_room_turns(
    lib_path: Path,
    turns: List[Tuple[int, str]],
    ctx: CallContext,
    graph_path: Optional[Path] = None,
    config_file: Optional[Path] = None,
    db_path: Optional[Path] = None,
    url_template: Optional[str] = None,
    publish_room_event: Optional[Callable[[str, dict], None]] = None,
) -> List[str]:
    lib = ctypes.CDLL(str(lib_path))
    lib.gclu_engine_create.argtypes = [ctypes.c_void_p]
    lib.gclu_engine_create.restype = ctypes.c_void_p
    lib.gclu_engine_load_graph_memory.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]
    lib.gclu_engine_load_graph_memory.restype = ctypes.c_int
    lib.gclu_engine_destroy.argtypes = [ctypes.c_void_p]
    lib.gclu_session_start.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.gclu_session_start.restype = ctypes.c_void_p
    lib.gclu_session_step.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p, ctypes.POINTER(_TurnResult)]
    lib.gclu_session_step.restype = ctypes.c_int
    lib.gclu_session_action_result.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p, ctypes.POINTER(_TurnResult)]
    lib.gclu_session_action_result.restype = ctypes.c_int
    lib.gclu_session_end.argtypes = [ctypes.c_void_p]

    if config_file:
        gdict = resolve_from_flat_file(config_file, ctx)
    elif db_path:
        gdict = resolve_from_sqlite_db(db_path, ctx)
    elif url_template:
        gdict = resolve_from_http(url_template, ctx)
    elif graph_path:
        gdict = json.loads(graph_path.read_text(encoding="utf-8"))
    else:
        raise ValueError("No graph or config source provided")

    raw = json.dumps(gdict).encode("utf-8")
    eng = lib.gclu_engine_create(None)
    assert lib.gclu_engine_load_graph_memory(eng, raw, len(raw), None) == 0
    sess = lib.gclu_session_start(eng, gdict["tenant_id"].encode("utf-8"), gdict["graph_id"].encode("utf-8"), ctx.call_id.encode("utf-8"))
    visited: List[str] = []
    res = _TurnResult()
    try:
        for kind, text in turns:
            assert lib.gclu_session_step(sess, kind, text.encode("utf-8"), ctypes.byref(res)) == 0
            nid = res.current_node_id.decode("utf-8")
            visited.append(nid)
            if publish_room_event:
                publish_room_event("gclu.events", {"node": nid, "outcome": res.outcome})
            if res.outcome == 1:
                assert lib.gclu_session_action_result(sess, 1, b"{}", ctypes.byref(res)) == 0
                nid2 = res.current_node_id.decode("utf-8")
                visited.append(nid2)
                if publish_room_event:
                    publish_room_event("gclu.events", {"node": nid2, "outcome": res.outcome})
        return visited
    finally:
        lib.gclu_session_end(sess)
        lib.gclu_engine_destroy(eng)
