from __future__ import annotations

from dataclasses import dataclass
from typing import Dict


@dataclass
class SipInvite:
    ruri_did: str
    trunk: str
    call_id: str


@dataclass
class RoutedSip:
    media_node: str
    headers: Dict[str, str]


TENANT_ROUTES = {
    "+61390001111": ("demo-bistro", "restaurant-booking", "2026.12.27-1", "sip:ast-01.gclu.local:5060"),
    "+61390002222": ("demo-retail", "order-status-ivr", "2026.12.27-1", "sip:fs-01.gclu.local:5060"),
}


def route_invite(invite: SipInvite, active_sessions: Dict[str, int], max_per_tenant: int = 100) -> RoutedSip:
    if invite.ruri_did not in TENANT_ROUTES:
        raise ValueError(f"404 Unknown DID {invite.ruri_did}")
    tenant, graph, rev, media = TENANT_ROUTES[invite.ruri_did]
    if active_sessions.get(tenant, 0) >= max_per_tenant:
        raise RuntimeError(f"503 Admission limit exceeded for {tenant}")
    active_sessions[tenant] = active_sessions.get(tenant, 0) + 1
    return RoutedSip(
        media_node=media,
        headers={
            "X-GCLU-Tenant": tenant,
            "X-GCLU-Graph": graph,
            "X-GCLU-Revision": rev,
        },
    )
