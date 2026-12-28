from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from opensips_gclu_router import SipInvite, route_invite


def test_opensips_tenant_routing_event_bus_and_config(tmp_path: Path) -> None:
    events: list[tuple[str, dict]] = []
    sessions: dict[str, int] = {}

    cfg = tmp_path / "opensips_routes.json"
    g1 = ROOT / "modules" / "examples" / "restaurant-booking.gclu.json"
    g2 = ROOT / "modules" / "examples" / "order-status-ivr.gclu.json"
    cfg.write_text(
        json.dumps({"routes": {"+61390001111": str(g1), "+61390002222": str(g2)}}),
        encoding="utf-8",
    )

    r1 = route_invite(
        SipInvite("+61390001111", "+61400111222", "trunk-au", "c1", {"X-GCLU-Tenant": "demo-bistro"}),
        sessions,
        config_file=cfg,
        default_media_node="sip:ast-01.gclu.local:5060",
        event_bus_emit=lambda name, payload: events.append((name, payload)),
    )
    assert r1.headers["X-GCLU-Tenant"] == "demo-bistro"
    assert r1.headers["X-GCLU-Graph"] == "restaurant-booking"
    assert events[0][0] == "E_GCLU_ROUTE"

    r2 = route_invite(
        SipInvite("+61390002222", "+61400111333", "trunk-au", "c2", {"X-GCLU-Tenant": "demo-retail"}),
        sessions,
        config_file=cfg,
        default_media_node="sip:fs-01.gclu.local:5060",
        event_bus_emit=lambda name, payload: events.append((name, payload)),
    )
    assert r2.headers["X-GCLU-Tenant"] == "demo-retail"
    assert r2.headers["X-GCLU-Graph"] == "order-status-ivr"
    assert len(events) == 2
