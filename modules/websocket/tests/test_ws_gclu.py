from __future__ import annotations

import asyncio
import json
import os
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import pytest
import websockets

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "jepa" / "src"))

from gclu_jepa.indexer import build_jepa_index
from gclu_jepa.server import create_server

GATEWAY_BIN = Path(os.environ.get("GCLU_WS_BIN", "/tmp/w/build-ws/gclu_ws_gateway"))
GRAPH_PATH = ROOT / "modules" / "examples" / "restaurant-booking.gclu.json"
TOKEN = "test-secret-token"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_health(url: str, ssl_ctx: ssl.SSLContext | None = None) -> None:
    for _ in range(50):
        try:
            with urllib.request.urlopen(url, timeout=1, context=ssl_ctx) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.1)
    raise RuntimeError(f"Gateway did not become healthy at {url}")


def _get_metrics(port: int, use_tls: bool = False) -> dict[str, float]:
    scheme = "https" if use_tls else "http"
    ctx = ssl._create_unverified_context() if use_tls else None
    with urllib.request.urlopen(f"{scheme}://127.0.0.1:{port}/metrics", timeout=2, context=ctx) as r:
        out: dict[str, float] = {}
        for line in r.read().decode("utf-8").splitlines():
            if not line or line.startswith("#"):
                continue
            k, v = line.rsplit(" ", 1)
            out[k] = float(v)
        return out


@pytest.fixture(scope="module")
def ws_env():
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        idx_path = build_jepa_index(GRAPH_PATH, tmp_path / "restaurant-booking.jepa.json")
        jepa_srv = create_server("127.0.0.1", 0, [idx_path])
        jepa_port = jepa_srv.server_address[1]
        threading.Thread(target=jepa_srv.serve_forever, daemon=True).start()

        cert_file = tmp_path / "cert.pem"
        key_file = tmp_path / "key.pem"
        subprocess.run(
            [
                "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                "-keyout", str(key_file), "-out", str(cert_file),
                "-days", "1", "-subj", "/CN=localhost",
            ],
            check=True,
            capture_output=True,
        )

        port = _free_port()
        env = os.environ.copy()
        env.update({
            "GCLU_GRAPH_PATH": str(GRAPH_PATH),
            "GCLU_JEPA_ENDPOINT": f"http://127.0.0.1:{jepa_port}",
            "GCLU_JEPA_TIMEOUT_MS": "50",
            "GCLU_ACTION_MODE": "mock",
            "GCLU_WS_TOKEN": TOKEN,
            "GCLU_WS_TENANT": "demo-bistro",
            "GCLU_WS_TLS_CERT": str(cert_file),
            "GCLU_WS_TLS_KEY": str(key_file),
            "GCLU_WS_MEDIA_DIR": str(tmp_path / "media"),
            "GCLU_WS_PORT": str(port),
        })
        proc = subprocess.Popen([str(GATEWAY_BIN)], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            ssl_ctx = ssl._create_unverified_context()
            _wait_health(f"https://127.0.0.1:{port}/health", ssl_ctx)
            yield port, ssl_ctx
        finally:
            proc.terminate()
            proc.wait(timeout=5)
            jepa_srv.shutdown()
            jepa_srv.server_close()


def test_handshake_auth_rejected(ws_env) -> None:
    port, ssl_ctx = ws_env

    async def run() -> None:
        with pytest.raises(Exception):
            async with websockets.connect(f"wss://127.0.0.1:{port}/?token=wrong-token", ssl=ssl_ctx):
                pass

    asyncio.run(run())
    m = _get_metrics(port, use_tls=True)
    assert m["gclu_ws_auth_rejected_total"] >= 1


def test_tenant_isolation_forbidden(ws_env) -> None:
    port, ssl_ctx = ws_env

    async def run() -> None:
        async with websockets.connect(
            f"wss://127.0.0.1:{port}/",
            extra_headers={"Authorization": f"Bearer {TOKEN}"},
            ssl=ssl_ctx,
        ) as ws:
            await ws.send(json.dumps({
                "type": "session.start",
                "tenant_id": "evil-tenant",
                "graph_id": "restaurant-booking",
                "call_id": "iso-1",
            }))
            msg = json.loads(await ws.recv())
            assert msg["type"] == "error"
            assert msg["code"] == "tenant_forbidden"

    asyncio.run(run())


def test_barge_in_dtmf_speech_jepa_and_binary_frames(ws_env) -> None:
    port, ssl_ctx = ws_env

    async def run() -> None:
        async with websockets.connect(
            f"wss://127.0.0.1:{port}/?token={TOKEN}",
            ssl=ssl_ctx,
        ) as ws:
            await ws.send(json.dumps({
                "type": "session.start",
                "tenant_id": "demo-bistro",
                "graph_id": "restaurant-booking",
                "call_id": "ws-jepa-1",
            }))
            # Greeting node has barge_in=true -> barge_in.flush + turn.result
            m1 = json.loads(await ws.recv())
            assert m1["type"] == "barge_in.flush"
            m2 = json.loads(await ws.recv())
            assert m2["type"] == "turn.result"
            assert m2["node_id"] == "n_greet"

            # Stream binary audio frames
            await ws.send(b"\xff" * 160)
            await ws.send(b"\xfe" * 160)

            # Indirect speech utterance -> JEPA fallback -> n_collect_party_size
            await ws.send(json.dumps({"type": "input.speech", "text": "can we grab a spot for dinner"}))
            flush = json.loads(await ws.recv())
            assert flush["type"] == "barge_in.flush"
            res = json.loads(await ws.recv())
            assert res["type"] == "turn.result"
            assert res["node_id"] == "n_collect_party_size"
            assert res["used_jepa"] is True

            # Complete booking with DTMF 8, 8, 1
            for d, expected_node in [("8", "n_collect_time"), ("8", "n_confirm_booking")]:
                await ws.send(json.dumps({"type": "input.dtmf", "digit": d}))
                f = json.loads(await ws.recv())
                assert f["type"] == "barge_in.flush"
                r = json.loads(await ws.recv())
                assert r["node_id"] == expected_node

            await ws.send(json.dumps({"type": "input.dtmf", "digit": "1"}))
            # Action node -> auto-dispatched -> terminal n_done
            seen = []
            for _ in range(5):
                pkt = json.loads(await ws.recv())
                if pkt["type"] == "turn.result":
                    seen.append(pkt["node_id"])
                    if pkt["outcome"] == "terminal":
                        break
            assert "n_done" in seen

    asyncio.run(run())
    m = _get_metrics(port, use_tls=True)
    assert m["gclu_ws_jepa_fallback_total"] >= 1
    assert m["gclu_ws_barge_in_flushes_total"] >= 4
    assert m["gclu_ws_frames_rx_total"] >= 6


def test_abrupt_socket_close_cleans_up_session(ws_env) -> None:
    port, ssl_ctx = ws_env

    async def run() -> None:
        ws = await websockets.connect(f"wss://127.0.0.1:{port}/?token={TOKEN}", ssl=ssl_ctx)
        await ws.send(json.dumps({
            "type": "session.start",
            "tenant_id": "demo-bistro",
            "graph_id": "restaurant-booking",
            "call_id": "abrupt-1",
        }))
        _ = await ws.recv()
        _ = await ws.recv()
        # Abruptly close transport without session.end
        ws.transport.close()

    asyncio.run(run())
    time.sleep(0.2)
    m = _get_metrics(port, use_tls=True)
    assert m["gclu_ws_connections_active"] == 0
