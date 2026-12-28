"""Local recording API with deterministic fault cases, synthetic orders, and caller authorization (C08, C13)."""
from __future__ import annotations

from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class RecordingAPIState:
    orders: Dict[str, Dict[str, Any]] = field(default_factory=lambda: {
        "123456": {"order_id": "123456", "caller_id": "+61400111222", "status": "dispatched", "expires_at": 4102444800},
        "654321": {"order_id": "654321", "caller_id": "+61400999888", "status": "expired", "expires_at": 1000},
    })
    bookings: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    effects_by_op: Dict[str, int] = field(default_factory=dict)
    recorded_requests: List[Dict[str, Any]] = field(default_factory=list)
    fault_mode: Optional[str] = None  # "reject", "timeout", "malformed", "lost_reply"
    lock: threading.Lock = field(default_factory=threading.Lock)

    def handle_request(self, method: str, path: str, headers: Dict[str, str], body: Dict[str, Any]) -> Tuple[int, bytes]:
        op_id = body.get("operation_id") or headers.get("X-Operation-Id", "")
        with self.lock:
            self.recorded_requests.append({
                "method": method,
                "path": path,
                "operation_id": op_id,
                "keys": sorted(body.keys()),
            })
            if self.fault_mode == "timeout":
                time.sleep(0.35)
                return 504, json.dumps({"status": "unknown", "error": "timeout"}).encode("utf-8")
            if self.fault_mode == "malformed":
                return 200, b"{not-valid-json"
            if self.fault_mode == "reject":
                return 422, json.dumps({"status": "rejected", "error": "business_rejected"}).encode("utf-8")

            if path == "/orders/lookup":
                order_id = str(body.get("order_id", ""))
                caller_id = str(body.get("caller_id") or headers.get("X-Caller-Id", ""))
                order = self.orders.get(order_id)
                if not order:
                    return 404, json.dumps({"status": "rejected", "error": "not_found"}).encode("utf-8")
                if order["caller_id"] != caller_id or time.time() > order["expires_at"]:
                    return 403, json.dumps({"status": "rejected", "error": "unauthorized"}).encode("utf-8")
                return 200, json.dumps({"status": order["status"], "order_id": order_id}).encode("utf-8")

            if path == "/bookings":
                if op_id and op_id in self.bookings:
                    booking = self.bookings[op_id]
                else:
                    booking = {
                        "status": "confirmed",
                        "booking_ref": f"RB-{len(self.bookings) + 1:03d}",
                        "operation_id": op_id,
                    }
                    if op_id:
                        self.bookings[op_id] = booking
                        self.effects_by_op[op_id] = self.effects_by_op.get(op_id, 0) + 1
                if self.fault_mode == "lost_reply":
                    return 502, b""
                return 200, json.dumps(booking).encode("utf-8")

            if path.startswith("/operations/"):
                q_op = path.split("/operations/", 1)[1]
                if q_op in self.bookings:
                    return 200, json.dumps(self.bookings[q_op]).encode("utf-8")
                return 404, json.dumps({"status": "not_found"}).encode("utf-8")

            return 404, json.dumps({"error": "unknown_path"}).encode("utf-8")


def start_recording_server(state: Optional[RecordingAPIState] = None) -> Tuple[ThreadingHTTPServer, RecordingAPIState, str]:
    api_state = state or RecordingAPIState()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _dispatch(self, method: str) -> None:
            length = int(self.headers.get("Content-Length", "0") or "0")
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                body = json.loads(raw.decode("utf-8")) if raw else {}
            except Exception:
                body = {}
            hdrs = {k: v for k, v in self.headers.items()}
            code, resp = api_state.handle_request(method, self.path, hdrs, body)
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(resp)))
            self.end_headers()
            if resp:
                self.wfile.write(resp)

        def do_POST(self) -> None:
            self._dispatch("POST")

        def do_GET(self) -> None:
            self._dispatch("GET")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    return server, api_state, url
