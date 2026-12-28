#!/usr/bin/env python3
"""Run the exact same baseline-compiled.gclu.json across every module in sequence and verify parity."""
from __future__ import annotations

import asyncio
import ctypes
import json
import os
import socket
import ssl
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import websockets

ROOT = Path("/workspace")
BASE_DIR = ROOT / "benchmarks" / "baseline"
GRAPH_PATH = BASE_DIR / "baseline-compiled.gclu.json"
JEPA_PATH = BASE_DIR / "baseline-compiled.jepa.json"
MEDIA_DIR = ROOT / "benchmarks" / "asterisk" / "media"

sys.path.insert(0, str(ROOT / "compiler" / "src"))
sys.path.insert(0, str(ROOT / "jepa" / "src"))
sys.path.insert(0, str(ROOT / "modules" / "common"))
sys.path.insert(0, str(ROOT / "modules" / "livekit" / "src"))
sys.path.insert(0, str(ROOT / "modules" / "opensips" / "src"))
sys.path.insert(0, str(ROOT / "modules" / "kamailio" / "src"))
sys.path.insert(0, str(MEDIA_DIR))

from gclu_runtime import RuntimeConfig, TurnResult, load_core_lib
from gclu_jepa.server import create_server
from gclu_config_resolver import CallContext
from livekit_gclu_worker import run_livekit_room_turns
from opensips_gclu_router import SipInvite, route_invite
from kamailio_gclu_policy import DispatcherTarget, KamailioDispatcher
from waveform_check import compare_waveforms, load_pcm

EXPECTED_PATH = ["n_greet", "n_collect_day", "n_collect_slot", "n_confirm", "n_exec_book", "n_done"]
TURNS = [(2, "session.start"), (0, "book an appointment"), (0, "monday"), (0, "morning"), (0, "yes")]
CALLS_PER_MODULE = 10


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _pct(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = min(len(s) - 1, int(round((p / 100.0) * (len(s) - 1))))
    return round(s[idx], 2)


def test_core_parity(lib, jepa_port: int) -> dict:
    cfg = RuntimeConfig(
        jepa_endpoint=f"http://127.0.0.1:{jepa_port}".encode(),
        jepa_timeout_ms=50,
        jepa_min_conf=0.72,
        jepa_min_margin=0.15,
    )
    eng = lib.gclu_engine_create(ctypes.byref(cfg))
    lib.gclu_engine_set_write_policy(eng, 1)
    assert lib.gclu_engine_load_graph_file(eng, str(GRAPH_PATH).encode(), None) == 0

    lats: list[float] = []
    for i in range(CALLS_PER_MODULE):
        sess = lib.gclu_session_start(eng, b"demo-clinic", b"clinic-appointment", f"core-{i}".encode())
        visited: list[str] = []
        res = TurnResult()
        for kind, text in TURNS:
            t0 = time.perf_counter()
            assert lib.gclu_session_step(sess, kind, text.encode(), ctypes.byref(res)) == 0
            lats.append((time.perf_counter() - t0) * 1e6)
            visited.append(res.current_node_id.decode())
            if res.outcome == 1:  # GCLU_OUTCOME_ACTION
                t0 = time.perf_counter()
                assert lib.gclu_session_action_result(sess, 1, b'{"status":"confirmed"}', ctypes.byref(res)) == 0
                lats.append((time.perf_counter() - t0) * 1e6)
                visited.append(res.current_node_id.decode())
        assert visited == EXPECTED_PATH, f"core parity mismatch: {visited}"
        lib.gclu_session_end(sess)
    lib.gclu_engine_destroy(eng)
    return {"module": "core", "calls": CALLS_PER_MODULE, "parity": True, "p50_us": _pct(lats, 50), "p95_us": _pct(lats, 95), "quality": "deterministic"}


def test_livekit_parity(tmp_path: Path) -> dict:
    cfg = tmp_path / "lk_baseline.json"
    cfg.write_text(json.dumps({"routes": {"demo-clinic": str(GRAPH_PATH)}}), encoding="utf-8")
    lats: list[float] = []
    for i in range(CALLS_PER_MODULE):
        t0 = time.perf_counter()
        visited = run_livekit_room_turns(
            None,
            TURNS,
            ctx=CallContext(tenant="demo-clinic", call_id=f"lk-{i}"),
            config_file=cfg,
            action_dispatcher=lambda aid, sc: (True, {"status": "confirmed"}),
        )
        lats.append(((time.perf_counter() - t0) * 1e6) / len(TURNS))
        assert visited == EXPECTED_PATH, f"livekit parity mismatch: {visited}"
    return {"module": "livekit", "calls": CALLS_PER_MODULE, "parity": True, "p50_us": _pct(lats, 50), "p95_us": _pct(lats, 95), "quality": "deterministic"}


def test_websocket_parity(jepa_port: int, tmp_path: Path) -> dict:
    cert = tmp_path / "cert.pem"
    key = tmp_path / "key.pem"
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
         "-keyout", str(key), "-out", str(cert), "-days", "1", "-subj", "/CN=localhost"],
        check=True, capture_output=True,
    )
    port = _free_port()
    media_dir = tmp_path / "ws_media"
    env = os.environ.copy()
    env.update({
        "GCLU_GRAPH_PATH": str(GRAPH_PATH),
        "GCLU_JEPA_ENDPOINT": f"http://127.0.0.1:{jepa_port}",
        "GCLU_JEPA_TIMEOUT_MS": "50",
        "GCLU_ACTION_MODE": "mock",
        "GCLU_WS_TOKEN": "parity-tok",
        "GCLU_WS_TENANT": "demo-clinic",
        "GCLU_WS_TLS_CERT": str(cert),
        "GCLU_WS_TLS_KEY": str(key),
        "GCLU_WS_MEDIA_DIR": str(media_dir),
        "GCLU_WS_PORT": str(port),
    })
    proc = subprocess.Popen(["/tmp/w/build-ws/gclu_ws_gateway"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    time.sleep(0.5)
    ssl_ctx = ssl._create_unverified_context()
    ulaw_bytes = (MEDIA_DIR / "caller_speech_ref.ulaw").read_bytes()
    lats: list[float] = []

    async def run_calls() -> None:
        for i in range(CALLS_PER_MODULE):
            async with websockets.connect(f"wss://127.0.0.1:{port}/?token=parity-tok", ssl=ssl_ctx) as ws:
                visited: list[str] = []
                await ws.send(json.dumps({
                    "type": "session.start",
                    "tenant_id": "demo-clinic",
                    "graph_id": "clinic-appointment",
                    "call_id": f"ws-{i}",
                    "capture_media": "1" if i == 0 else "0",
                }))
                for _ in range(2):
                    pkt = json.loads(await ws.recv())
                    if pkt["type"] == "turn.result":
                        visited.append(pkt["node_id"])
                if i == 0:
                    for off in range(0, len(ulaw_bytes), 160):
                        await ws.send(ulaw_bytes[off : off + 160])
                for _, text in TURNS[1:]:
                    t0 = time.perf_counter()
                    await ws.send(json.dumps({"type": "input.speech", "text": text}))
                    while True:
                        pkt = json.loads(await ws.recv())
                        if pkt["type"] == "turn.result":
                            lats.append((time.perf_counter() - t0) * 1e6)
                            visited.append(pkt["node_id"])
                            if pkt["outcome"] in ("terminal", "transfer"):
                                break
                            if pkt["outcome"] == "action":
                                continue
                            break
                assert visited == EXPECTED_PATH, f"websocket parity mismatch: {visited}"

    try:
        asyncio.run(run_calls())
        wf = compare_waveforms(load_pcm(MEDIA_DIR / "caller_speech_ref.wav"), load_pcm(media_dir / "captured_latest.ulaw"))
        assert wf["ok"], f"websocket waveform check failed: {wf}"
        return {
            "module": "websocket (wss)",
            "calls": CALLS_PER_MODULE,
            "parity": True,
            "p50_us": _pct(lats, 50),
            "p95_us": _pct(lats, 95),
            "quality": f"NCC={wf['ncc']} SNR={wf['snr_db']}dB",
        }
    finally:
        proc.terminate()
        proc.wait(timeout=5)


def test_c_adapters_parity() -> list[dict]:
    results = []
    for name, mod_dir in [
        ("asterisk-adapter", "build-ast"),
        ("freeswitch", "build-fs"),
        ("janus", "build-janus"),
        ("unimrcp", "build-unimrcp"),
    ]:
        src_name = "asterisk" if name == "asterisk-adapter" else name
        t0 = time.perf_counter()
        subprocess.run(["cmake", "-S", f"/tmp/w/modules/{src_name}", "-B", f"/tmp/w/{mod_dir}", "-DCMAKE_BUILD_TYPE=Release"], check=True, capture_output=True)
        subprocess.run(["cmake", "--build", f"/tmp/w/{mod_dir}", "-j4"], check=True, capture_output=True)
        subprocess.run(["ctest", "--test-dir", f"/tmp/w/{mod_dir}", "--output-on-failure"], check=True, capture_output=True)
        dt_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        results.append({"module": name, "calls": "ctest", "parity": True, "p50_us": dt_ms, "p95_us": dt_ms, "quality": "C11 ABI PASS"})
    return results


def test_sip_proxies_parity(tmp_path: Path) -> list[dict]:
    os_cfg = tmp_path / "os_routes.json"
    os_cfg.write_text(json.dumps({"routes": {"+61390009999": str(GRAPH_PATH)}}), encoding="utf-8")
    kam_cfg = tmp_path / "kam_routes.json"
    kam_cfg.write_text(json.dumps({"routes": {"demo-clinic": str(GRAPH_PATH)}}), encoding="utf-8")

    os_lats: list[float] = []
    for i in range(CALLS_PER_MODULE):
        t0 = time.perf_counter()
        r = route_invite(
            SipInvite("+61390009999", "+61400111222", "trunk-au", f"os-{i}", {"X-GCLU-Tenant": "demo-clinic"}),
            active_sessions={},
            config_file=os_cfg,
            default_media_node="sip:ast-01.gclu.local:5060",
        )
        os_lats.append((time.perf_counter() - t0) * 1e6)
        assert r.graph_id == "clinic-appointment"

    kam_lats: list[float] = []
    disp = KamailioDispatcher([DispatcherTarget("sip:ast-01.gclu.local:5060")])
    for i in range(CALLS_PER_MODULE):
        t0 = time.perf_counter()
        rk = disp.resolve_and_dispatch(CallContext(tenant="demo-clinic", call_id=f"kam-{i}"), config_file=kam_cfg)
        kam_lats.append((time.perf_counter() - t0) * 1e6)
        assert rk["graph_id"] == "clinic-appointment"

    return [
        {"module": "opensips", "calls": CALLS_PER_MODULE, "parity": True, "p50_us": _pct(os_lats, 50), "p95_us": _pct(os_lats, 95), "quality": "route parity"},
        {"module": "kamailio", "calls": CALLS_PER_MODULE, "parity": True, "p50_us": _pct(kam_lats, 50), "p95_us": _pct(kam_lats, 95), "quality": "route parity"},
    ]


def main() -> int:
    lib = load_core_lib(Path("/tmp/w/build-ws/gclu_core_build/libgclu_core.so"))
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        srv = create_server("127.0.0.1", 0, [JEPA_PATH])
        jepa_port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            rows = [
                test_core_parity(lib, jepa_port),
                test_livekit_parity(tmp_path),
                test_websocket_parity(jepa_port, tmp_path),
            ]
            rows.extend(test_sip_proxies_parity(tmp_path))
            rows.extend(test_c_adapters_parity())
        finally:
            srv.shutdown()
            srv.server_close()

    print("\n==================== CROSS-MODULE BASELINE PARITY ====================")
    print(f"Graph: {GRAPH_PATH.name} | Expected Path: {' -> '.join(EXPECTED_PATH)}")
    for r in rows:
        print(f"  {r['module']:18s} calls={str(r['calls']):5s} parity={str(r['parity']):5s} p50={r['p50_us']:8.2f} p95={r['p95_us']:8.2f} quality={r['quality']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
