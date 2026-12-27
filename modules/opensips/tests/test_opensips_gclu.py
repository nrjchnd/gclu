from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from opensips_gclu_router import SipInvite, route_invite


def test_opensips_tenant_routing_and_admission() -> None:
    sessions: dict[str, int] = {}
    r1 = route_invite(SipInvite("+61390001111", "trunk-au", "c1"), sessions)
    assert r1.headers["X-GCLU-Tenant"] == "demo-bistro"
    assert r1.headers["X-GCLU-Graph"] == "restaurant-booking"
    assert r1.headers["X-GCLU-Revision"] == "2026.12.27-1"

    r2 = route_invite(SipInvite("+61390002222", "trunk-au", "c2"), sessions)
    assert r2.headers["X-GCLU-Tenant"] == "demo-retail"
    assert r2.headers["X-GCLU-Graph"] == "order-status-ivr"
