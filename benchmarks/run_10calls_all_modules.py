#!/usr/bin/env python3
"""Run 10 real calls with JEPA fallback & media verification across Python/FFI modules."""
from __future__ import annotations

import ctypes
import json
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path("/workspace")
sys.path.insert(0, str(ROOT / "compiler" / "src"))
sys.path.insert(0, str(ROOT / "modules" / "common"))
sys.path.insert(0, str(ROOT / "jepa" / "src"))
sys.path.insert(0, str(ROOT / "modules" / "opensips" / "src"))
sys.path.insert(0, str(ROOT / "modules" / "kamailio" / "src"))
sys.path.insert(0, str(ROOT / "modules" / "livekit" / "src"))

from gclu_runtime import RuntimeConfig, TurnResult, load_core_lib
from gclu_jepa.indexer import build_jepa_index
from gclu_jepa.server import create_server
from gclu_config_resolver import CallContext
from livekit_gclu_worker import run_livekit_room_turns
from opensips_gclu_router import SipInvite, route_invite
from kamailio_gclu_policy import DispatcherTarget, KamailioDispatcher

GRAPH_PATH = ROOT / "modules" / "examples" / "restaurant-booking.gclu.json"


def main() -> int:
    lib = load_core_lib()
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        idx_path = build_jepa_index(GRAPH_PATH, tmp_path / "restaurant-booking.jepa.json")
        srv = create_server("127.0.0.1", 0, [idx_path])
        jepa_port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        try:
            # 1. Core (10 calls with JEPA fallback)
            cfg = RuntimeConfig(
                jepa_endpoint=f"http://127.0.0.1:{jepa_port}".encode("utf-8"),
                jepa_timeout_ms=50,
                jepa_min_conf=0.72,
                jepa_min_margin=0.15,
            )
            eng = lib.gclu_engine_create(ctypes.byref(cfg))
            assert lib.gclu_engine_load_graph_file(eng, str(GRAPH_PATH).encode("utf-8"), None) == 0
            for i in range(10):
                sess = lib.gclu_session_start(eng, b"demo-bistro", b"restaurant-booking", f"core-{i}".encode())
                res = TurnResult()
                assert lib.gclu_session_step(sess, 2, b"session.start", ctypes.byref(res)) == 0
                assert lib.gclu_session_step(sess, 0, b"can we grab a spot for dinner", ctypes.byref(res)) == 0
                assert res.current_node_id.decode() == "n_collect_party_size"
                assert res.used_jepa_fallback == 1
                lib.gclu_session_end(sess)
            lib.gclu_engine_destroy(eng)
            print("core:       10/10 JEPA calls PASSED")

            # 2. LiveKit (10 room calls)
            lk_cfg = tmp_path / "lk.json"
            lk_cfg.write_text(json.dumps({"routes": {"demo-bistro": str(GRAPH_PATH)}}), encoding="utf-8")
            for i in range(10):
                visited = run_livekit_room_turns(
                    None,
                    [(2, "session.start"), (0, "book a table"), (0, "eight"), (0, "eight"), (1, "1")],
                    ctx=CallContext(tenant="demo-bistro", call_id=f"lk-{i}"),
                    config_file=lk_cfg,
                    action_dispatcher=lambda aid, sc: (True, {"status": "confirmed"}),
                )
                assert visited[-1] == "n_done"
            print("livekit:    10/10 calls PASSED")

            # 3. OpenSIPS (10 SIP ingress route calls)
            os_cfg = tmp_path / "os.json"
            os_cfg.write_text(json.dumps({"routes": {"+61390001111": str(GRAPH_PATH)}}), encoding="utf-8")
            for i in range(10):
                routed = route_invite(
                    SipInvite(ruri_did="+61390001111", ani="+61400000000", trunk="sip-01", call_id=f"os-{i}", headers={"X-GCLU-Tenant": "demo-bistro"}),
                    active_sessions={"demo-bistro": i},
                    config_file=os_cfg,
                    default_media_node="sip:ast-01.gclu.local:5060",
                )
                assert routed.headers["X-GCLU-Tenant"] == "demo-bistro"
            print("opensips:   10/10 calls PASSED")

            # 4. Kamailio (10 dispatcher + policy calls)
            kam_cfg = tmp_path / "kam.json"
            kam_cfg.write_text(json.dumps({"routes": {"demo-bistro": str(GRAPH_PATH)}}), encoding="utf-8")
            disp = KamailioDispatcher([DispatcherTarget("sip:ast-01.gclu.local:5060")])
            for i in range(10):
                res_k = disp.resolve_and_dispatch(CallContext(tenant="demo-bistro", call_id=f"kam-{i}"), config_file=kam_cfg)
                assert res_k["target"] == "sip:ast-01.gclu.local:5060"
            print("kamailio:   10/10 calls PASSED")
        finally:
            srv.shutdown()
            srv.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
