from __future__ import annotations

import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, "/app/jepa/src")
from gclu_jepa.indexer import build_jepa_index
from gclu_jepa.predictor import JepaPredictor

GRAPH_PATH = Path(os.environ.get("GCLU_GRAPH_PATH", "/app/examples/restaurant-booking.gclu.json"))
PORT = int(os.environ.get("JEPA_PORT", "8090"))
ESTIMATE_MS = float(os.environ.get("JEPA_ESTIMATE_MS", "50.0"))

_lock = threading.Lock()
_metrics = {
    "predictions_total": 0,
    "predictions_confident": 0,
    "predictions_uncertain": 0,
    "latency_ms_sum": 0.0,
    "breaches_total": 0,
    "lat_le_1": 0,
    "lat_le_5": 0,
    "lat_le_15": 0,
    "lat_le_50": 0,
    "lat_inf": 0,
}


def make_handler(predictor: JepaPredictor):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_GET(self) -> None:
            if self.path == "/health":
                body = json.dumps({
                    "status": "ok",
                    "loaded_graphs": list(predictor.indexes.keys()),
                }).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/metrics":
                with _lock:
                    m = dict(_metrics)
                lines = [
                    "# HELP gclu_jepa_predictions_total Total JEPA /predict requests",
                    "# TYPE gclu_jepa_predictions_total counter",
                    f"gclu_jepa_predictions_total {m['predictions_total']}",
                    "# HELP gclu_jepa_predictions_confident Predictions meeting >= 0.72 confidence",
                    "# TYPE gclu_jepa_predictions_confident counter",
                    f"gclu_jepa_predictions_confident {m['predictions_confident']}",
                    "# HELP gclu_jepa_predictions_uncertain Predictions below confidence threshold",
                    "# TYPE gclu_jepa_predictions_uncertain counter",
                    f"gclu_jepa_predictions_uncertain {m['predictions_uncertain']}",
                    "# HELP gclu_jepa_estimate_breaches_total JEPA predictions exceeding 50ms estimate",
                    "# TYPE gclu_jepa_estimate_breaches_total counter",
                    f"gclu_jepa_estimate_breaches_total {m['breaches_total']}",
                    "# HELP gclu_jepa_latency_ms JEPA prediction latency histogram",
                    "# TYPE gclu_jepa_latency_ms histogram",
                    f'gclu_jepa_latency_ms_bucket{{le="1"}} {m["lat_le_1"]}',
                    f'gclu_jepa_latency_ms_bucket{{le="5"}} {m["lat_le_5"]}',
                    f'gclu_jepa_latency_ms_bucket{{le="15"}} {m["lat_le_15"]}',
                    f'gclu_jepa_latency_ms_bucket{{le="50"}} {m["lat_le_50"]}',
                    f'gclu_jepa_latency_ms_bucket{{le="+Inf"}} {m["lat_inf"]}',
                    f"gclu_jepa_latency_ms_sum {m['latency_ms_sum']:.3f}",
                    f"gclu_jepa_latency_ms_count {m['lat_inf']}",
                ]
                body = ("\n".join(lines) + "\n").encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; version=0.0.4")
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
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 65536:
                self.send_response(400)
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

            with _lock:
                _metrics["predictions_total"] += 1
                _metrics["latency_ms_sum"] += elapsed_ms
                if cands and cands[0].confidence >= 0.72:
                    _metrics["predictions_confident"] += 1
                else:
                    _metrics["predictions_uncertain"] += 1
                if elapsed_ms > ESTIMATE_MS:
                    _metrics["breaches_total"] += 1
                if elapsed_ms <= 1.0:
                    _metrics["lat_le_1"] += 1
                if elapsed_ms <= 5.0:
                    _metrics["lat_le_5"] += 1
                if elapsed_ms <= 15.0:
                    _metrics["lat_le_15"] += 1
                if elapsed_ms <= 50.0:
                    _metrics["lat_le_50"] += 1
                _metrics["lat_inf"] += 1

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
                self.close_connection = True

    return Handler


def main() -> None:
    idx_path = build_jepa_index(GRAPH_PATH, Path("/tmp/restaurant-booking.jepa.json"))
    predictor = JepaPredictor()
    predictor.load_index(idx_path)
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), make_handler(predictor))
    print(f"JEPA service listening on :{PORT} with index {idx_path}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
