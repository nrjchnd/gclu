from __future__ import annotations

import ctypes
import json
import sys
from pathlib import Path
from typing import Callable, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))
COMPILER_SRC = Path(__file__).resolve().parents[3] / "compiler" / "src"
if str(COMPILER_SRC) not in sys.path:
    sys.path.insert(0, str(COMPILER_SRC))
from gclu_config_resolver import (
    CallContext,
    resolve_from_flat_file,
    resolve_from_http,
    resolve_from_sqlite_db,
)
from gclu_runtime import TurnResult, load_core_lib


def run_livekit_room_turns(
    lib_path: Optional[Path],
    turns: List[Tuple[int, str]],
    ctx: CallContext,
    graph_path: Optional[Path] = None,
    config_file: Optional[Path] = None,
    db_path: Optional[Path] = None,
    url_template: Optional[str] = None,
    publish_room_event: Optional[Callable[[str, dict], None]] = None,
    action_dispatcher: Optional[Callable[[str, dict], Tuple[bool, dict]]] = None,
) -> List[str]:
    lib = load_core_lib(lib_path)

    if config_file:
        gdict = resolve_from_flat_file(config_file, ctx)
    elif db_path:
        gdict = resolve_from_sqlite_db(db_path, ctx)
    elif url_template:
        gdict = resolve_from_http(url_template, ctx)
    elif graph_path:
        gdict = json.loads(graph_path.read_text(encoding="utf-8"))
        if ctx.tenant and gdict.get("tenant_id") != ctx.tenant:
            raise ValueError("identity_conflict")
        if ctx.graph_id and gdict.get("graph_id") != ctx.graph_id:
            raise ValueError("identity_conflict")
    else:
        raise ValueError("No graph or config source provided")

    raw = json.dumps(gdict).encode("utf-8")
    eng = None
    sess = None
    visited: List[str] = []
    try:
        eng = lib.gclu_engine_create(None)
        if not eng:
            raise RuntimeError("gclu_engine_create returned a null engine")
        status = lib.gclu_engine_load_graph_memory(eng, raw, len(raw), None)
        if status != 0:
            raise RuntimeError(f"gclu_engine_load_graph_memory failed with status {status}")
        sess = lib.gclu_session_start(
            eng, gdict["tenant_id"].encode("utf-8"), gdict["graph_id"].encode("utf-8"), ctx.call_id.encode("utf-8")
        )
        if not sess:
            raise RuntimeError("gclu_session_start returned a null session")
        for kind, text in turns:
            res = TurnResult()
            status = lib.gclu_session_step(sess, kind, text.encode("utf-8"), ctypes.byref(res))
            if status != 0:
                raise RuntimeError(f"gclu_session_step failed with status {status}")
            if not res.current_node_id:
                raise RuntimeError("gclu_session_step returned no current node id")
            nid = res.current_node_id.decode("utf-8")
            visited.append(nid)
            if publish_room_event:
                publish_room_event("gclu.events", {"node": nid, "outcome": res.outcome})
            if res.outcome == 1:
                action_id = res.action_id.decode("utf-8") if res.action_id else ""
                payload: bytes
                success = False
                try:
                    action = gdict.get("actions", {}).get(action_id) if action_id else None
                    if action_dispatcher is None:
                        raise RuntimeError("No action dispatcher is configured")
                    if not action_id or not isinstance(action, dict):
                        raise RuntimeError(f"Action {action_id!r} is not defined by the graph")
                    required = action.get("required_entities", [])
                    entities = {}
                    for name in required:
                        raw_value = lib.gclu_session_get_entity(sess, name.encode("utf-8"))
                        if not raw_value:
                            raise RuntimeError(f"Required action entity {name!r} is unavailable")
                        entities[name] = raw_value.decode("utf-8")
                    returned = action_dispatcher(action_id, {"action": action, "entities": entities})
                    if (
                        not isinstance(returned, tuple)
                        or len(returned) != 2
                        or type(returned[0]) is not bool
                        or not isinstance(returned[1], dict)
                    ):
                        raise RuntimeError("invalid_action_result")
                    success, result = returned
                    if success:
                        payload = json.dumps(result, separators=(",", ":"), allow_nan=False).encode("utf-8")
                    else:
                        success = False
                        payload = b'{"error":"action_failed"}'
                except Exception:
                    success = False
                    payload = b'{"error":"action_dispatch_failed"}'
                status = lib.gclu_session_action_result(sess, int(success), payload, ctypes.byref(res))
                if status != 0:
                    raise RuntimeError(f"gclu_session_action_result failed with status {status}")
                if not res.current_node_id:
                    raise RuntimeError("gclu_session_action_result returned no current node id")
                nid2 = res.current_node_id.decode("utf-8")
                visited.append(nid2)
                if publish_room_event:
                    publish_room_event("gclu.events", {"node": nid2, "outcome": res.outcome})
        return visited
    finally:
        if sess:
            lib.gclu_session_end(sess)
        if eng:
            lib.gclu_engine_destroy(eng)
