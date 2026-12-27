from __future__ import annotations

import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import List
from .predictor import JepaPredictor


def create_server(host: str, port: int, index_paths: List[Path], artificial_delay_ms: int = 0) -> ThreadingHTTPServer:
    predictor = JepaPredictor()
    for p in index_paths:
        predictor.load_index(p)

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
            req = json.loads(self.rfile.read(length).decode("utf-8"))
            t0 = time.perf_counter()
            cands = predictor.predict(
                graph_id=req["graph_id"],
                utterance=req["utterance"],
                permitted_candidate_ids=req.get("permitted_candidate_ids", []),
            )
            elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            body = json.dumps({
                "candidates": [{"node_id": c.node_id, "confidence": c.confidence} for c in cands],
                "latency_ms": elapsed_ms,
                "timed_out": False,
            }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return ThreadingHTTPServer((host, port), Handler)
