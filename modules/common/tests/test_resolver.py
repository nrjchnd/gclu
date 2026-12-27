from __future__ import annotations

import json
import sqlite3
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "modules" / "common"))

from gclu_config_resolver import (
    CallContext,
    expand_template,
    resolve_from_flat_file,
    resolve_from_http,
    resolve_from_sqlite_db,
)


def test_multi_source_per_call_graph_resolution(tmp_path: Path) -> None:
    gpath = ROOT / "modules" / "examples" / "restaurant-booking.gclu.json"
    raw_graph = gpath.read_text(encoding="utf-8")
    ctx = CallContext(
        did="+61390001111",
        ani="+61400111222",
        tenant="demo-bistro",
        graph_id="restaurant-booking",
        call_id="c-900",
        headers={"X-GCLU-Tenant": "demo-bistro"},
    )

    # 1. Flat-file config resolution
    flat = tmp_path / "routes.json"
    flat.write_text(json.dumps({"routes": {"+61390001111": str(gpath)}}), encoding="utf-8")
    assert resolve_from_flat_file(flat, ctx)["graph_id"] == "restaurant-booking"

    # 2. Database resolution (SQLite host DB)
    db = tmp_path / "gclu.db"
    conn = sqlite3.connect(str(db))
    conn.execute("CREATE TABLE gclu_routes (did TEXT, tenant TEXT, graph_json TEXT)")
    conn.execute("INSERT INTO gclu_routes VALUES (?, ?, ?)", (ctx.did, ctx.tenant, raw_graph))
    conn.commit()
    conn.close()
    assert resolve_from_sqlite_db(db, ctx)["graph_id"] == "restaurant-booking"

    # 3. HTTP endpoint with template variables ({did}, {ani}, {tenant}, {header.X-GCLU-Tenant})
    seen_paths: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_GET(self) -> None:
            seen_paths.append(self.path)
            body = raw_graph.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        tmpl = f"http://127.0.0.1:{port}/graphs?did={{did}}&ani={{ani}}&tenant={{tenant}}&hdr={{header.X-GCLU-Tenant}}"
        g = resolve_from_http(tmpl, ctx)
        assert g["graph_id"] == "restaurant-booking"
        assert "did=%2B61390001111" in seen_paths[0]
        assert "hdr=demo-bistro" in seen_paths[0]
    finally:
        srv.shutdown()
        srv.server_close()
