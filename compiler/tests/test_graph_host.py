from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "compiler" / "src"))

from gclu_compiler.graph_host import GraphHostRegistry, create_graph_host_server


def test_graph_host_resolve_by_tenant_did_ani_and_sip_header() -> None:
    reg = GraphHostRegistry()
    reg.load_directory(ROOT / "modules" / "examples")
    reg.set_routes([
        {"match": {"headers": {"X-GCLU-Route-Tag": "vip-retail"}}, "tenant_id": "demo-retail", "graph_id": "order-status-ivr"},
        {"match": {"did": "+61390001111"}, "tenant_id": "demo-bistro", "graph_id": "restaurant-booking"},
        {"match": {"ani_prefix": "+61499"}, "tenant_id": "demo-retail", "graph_id": "order-status-ivr"},
    ])
    reg.configure_auth({"demo-bistro": "tok-bistro", "demo-retail": "tok-retail"})

    srv = create_graph_host_server("127.0.0.1", 0, reg)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    try:
        # 1. Missing auth -> 401
        with pytest.raises(urllib.error.HTTPError) as exc:
            opener.open(f"http://127.0.0.1:{port}/v1/graphs/resolve?did=%2B61390001111")
        assert exc.value.code == 401

        # 2. Resolve by DID with valid token
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/graphs/resolve?did=%2B61390001111",
            headers={"Authorization": "Bearer tok-bistro"},
        )
        with opener.open(req) as resp:
            assert resp.status == 200
            assert resp.headers["X-GCLU-Tenant"] == "demo-bistro"
            assert resp.headers["X-GCLU-Graph"] == "restaurant-booking"
            assert len(resp.headers["X-GCLU-SHA256"]) == 64

        # 3. Resolve by SIP header
        req2 = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/graphs/resolve?did=%2B61390001111",
            headers={"Authorization": "Bearer tok-retail", "X-GCLU-Route-Tag": "vip-retail"},
        )
        with opener.open(req2) as resp2:
            assert resp2.headers["X-GCLU-Graph"] == "order-status-ivr"

        # 4. Resolve by ANI prefix
        req3 = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/graphs/resolve?ani=%2B61499123456",
            headers={"Authorization": "Bearer tok-retail"},
        )
        with opener.open(req3) as resp3:
            assert resp3.headers["X-GCLU-Graph"] == "order-status-ivr"
    finally:
        srv.shutdown()
        srv.server_close()


def test_graph_host_revisions_live_switch_retrain_and_ui(tmp_path: Path) -> None:
    reg = GraphHostRegistry(persist_dir=tmp_path / "revs")
    reg.load_directory(ROOT / "modules" / "examples")
    reg.set_routes([{"match": {"did": "1001"}, "tenant_id": "demo-bistro", "graph_id": "restaurant-booking"}])

    srv = create_graph_host_server("127.0.0.1", 0, reg)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    try:
        # 1. Web UI served at /
        with opener.open(f"http://127.0.0.1:{port}/") as ui_resp:
            assert ui_resp.status == 200
            assert b"GCLU Compiler" in ui_resp.read()

        # 2. Retrain with bulk JSON call transcripts + Markdown KB (auto_activate=False)
        retrain_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/graphs/demo-bistro/restaurant-booking/retrain",
            data=json.dumps({
                "new_revision": "2026.12.28-rev2",
                "kb_markdown": ["## Patio\nBook patio tables for evening service."],
                "call_transcripts": [
                    {"turns": [{"speaker": "caller", "text": "book a patio table"}]},
                    "can we reserve for dinner",
                ],
                "auto_activate": False,
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(retrain_req) as r_resp:
            r_data = json.loads(r_resp.read().decode("utf-8"))
            assert r_data["passed"] is True
            assert r_data["revision"] == "2026.12.28-rev2"
            assert r_data["activated"] is False
            assert r_data["utterances_added"] == 2

        # 3. Active revision is still original (only one active at a time)
        with opener.open(f"http://127.0.0.1:{port}/v1/graphs/resolve?did=1001") as res1:
            orig_rev = res1.headers["X-GCLU-Revision"]
            assert orig_rev != "2026.12.28-rev2"

        # 4. Live-switch to 2026.12.28-rev2
        act_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/graphs/demo-bistro/restaurant-booking/activate",
            data=json.dumps({"revision": "2026.12.28-rev2"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(act_req) as a_resp:
            assert a_resp.status == 200

        with opener.open(f"http://127.0.0.1:{port}/v1/graphs/resolve?did=1001") as res2:
            assert res2.headers["X-GCLU-Revision"] == "2026.12.28-rev2"

        # 5. Live rollback to original revision
        rb_req = urllib.request.Request(
            f"http://127.0.0.1:{port}/v1/graphs/demo-bistro/restaurant-booking/activate",
            data=json.dumps({"revision": orig_rev}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(rb_req) as rb_resp:
            assert rb_resp.status == 200
        with opener.open(f"http://127.0.0.1:{port}/v1/graphs/resolve?did=1001") as res3:
            assert res3.headers["X-GCLU-Revision"] == orig_rev
    finally:
        srv.shutdown()
        srv.server_close()
        reg.close()


def test_graph_host_sqlite_persistence_across_restart(tmp_path: Path) -> None:
    db_file = tmp_path / "gclu_compiler.db"
    reg1 = GraphHostRegistry(db_path=db_file)
    reg1.ensure_tenant("acme-corp", "Acme Corp")
    reg1.load_directory(ROOT / "modules" / "examples")
    reg1.add_route("demo-bistro", "restaurant-booking", {"did": "+61390007777"})
    r = reg1.retrain_graph(
        tenant_id="demo-bistro",
        graph_id="restaurant-booking",
        new_revision="2026.12.28-sqlite-v2",
        kb_markdown=["## VIP\nVIP callers"],
        call_transcripts=["vip table please"],
        auto_activate=True,
    )
    assert r["passed"] is True
    reg1.close()

    # Reopen from the same SQLite DB
    reg2 = GraphHostRegistry(db_path=db_file)
    try:
        tenants = [t["tenant_id"] for t in reg2.list_tenants()]
        assert "acme-corp" in tenants
        assert "demo-bistro" in tenants
        resolved = reg2.resolve(did="+61390007777")
        assert resolved is not None
        _, doc, _ = resolved
        assert doc["revision"] == "2026.12.28-sqlite-v2"
        assert len(reg2.list_audit()) >= 2
    finally:
        reg2.close()
