from __future__ import annotations

import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("MOCK_API_PORT", "8080"))
DELAY_MS = int(os.environ.get("MOCK_API_DELAY_MS", "5"))

_lock = threading.Lock()
_count = 0


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return

    def do_GET(self) -> None:
        if self.path == "/health":
            body = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/metrics":
            with _lock:
                c = _count
            body = (
                "# HELP mock_reservations_total Total reservations booked\n"
                "# TYPE mock_reservations_total counter\n"
                f"mock_reservations_total {c}\n"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0"))
        if length > 0:
            _ = self.rfile.read(length)
        if DELAY_MS > 0:
            time.sleep(DELAY_MS / 1000.0)
        with _lock:
            global _count
            _count += 1
            ref = f"BISTRO-{1000 + _count}"
        body = json.dumps({"booking_ref": ref, "status": "confirmed"}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"Mock Reservation API listening on :{PORT}", flush=True)
    srv.serve_forever()
