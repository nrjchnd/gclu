from __future__ import annotations

import json
import os
import socketserver
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import List
from .predictor import JepaPredictor


def _make_handler(predictor: JepaPredictor, artificial_delay_ms: int):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_GET(self) -> None:
            if self.path == "/health":
                body = json.dumps({"status": "ok", "loaded_graphs": list(predictor.indexes.keys())}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self) -> None:
            if self.path != "/predict":
                self.send_response(404)
                self.end_headers()
                return
            if artificial_delay_ms > 0:
                time.sleep(artificial_delay_ms / 1000.0)
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 65536:
                self.send_response(413 if length > 65536 else 400)
                self.end_headers()
                return
            req = json.loads(self.rfile.read(length).decode("utf-8"))
            t0 = time.perf_counter()
            cands = predictor.predict(
                graph_id=req["graph_id"],
                utterance=req["utterance"],
                permitted_candidate_ids=req.get("permitted_candidate_ids", []),
                tenant_id=req.get("tenant_id", ""),
                revision=req.get("revision", ""),
            )
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            body = json.dumps({
                "candidates": [
                    {"node_id": c.node_id, "confidence": c.confidence, "raw_similarity": c.raw_similarity}
                    for c in cands
                ],
                "latency_ms": elapsed_ms,
                "timed_out": False,
            }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            try:
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                # A caller can legitimately abandon a prediction at its deadline.
                self.close_connection = True

    return Handler


def create_server(host: str, port: int, index_paths: List[Path], artificial_delay_ms: int = 0) -> ThreadingHTTPServer:
    predictor = JepaPredictor()
    for p in index_paths:
        predictor.load_index(p)
    return ThreadingHTTPServer((host, port), _make_handler(predictor, artificial_delay_ms))


def create_uds_server(socket_path: Path, index_paths: List[Path], artificial_delay_ms: int = 0):
    """P8-09: Unix Domain Socket HTTP server for low-latency local sidecar mode."""
    predictor = JepaPredictor()
    for p in index_paths:
        predictor.load_index(p)
    if socket_path.exists():
        os.unlink(socket_path)

    class UnixHTTPServer(socketserver.ThreadingUnixStreamServer):
        pass

    return UnixHTTPServer(str(socket_path), _make_handler(predictor, artificial_delay_ms))
