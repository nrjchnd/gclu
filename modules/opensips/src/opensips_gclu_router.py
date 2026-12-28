from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))
from gclu_config_resolver import (
    CallContext,
    resolve_from_flat_file,
    resolve_from_http,
    resolve_from_sqlite_db,
)


@dataclass
class SipInvite:
    ruri_did: str
    ani: str
    trunk: str
    call_id: str
    headers: Dict[str, str] = field(default_factory=dict)


@dataclass
class RoutedSip:
    media_node: str
    headers: Dict[str, str]
    graph_id: str
    revision: str


def route_invite(
    invite: SipInvite,
    active_sessions: Dict[str, int],
    max_per_tenant: int = 100,
    config_file: Optional[Path] = None,
    db_path: Optional[Path] = None,
    url_template: Optional[str] = None,
    routes: Optional[Dict[str, tuple]] = None,
    default_media_node: Optional[str] = None,
    event_bus_emit: Optional[Callable[[str, dict], None]] = None,
) -> RoutedSip:
    route_table = routes or {}
    if invite.ruri_did not in route_table and not (config_file or db_path or url_template):
        raise ValueError(f"404 Unknown DID {invite.ruri_did}")

    tenant, graph_id, rev, media = route_table.get(
        invite.ruri_did,
        (
            invite.headers.get("X-GCLU-Tenant", ""),
            invite.headers.get("X-GCLU-Graph", ""),
            invite.headers.get("X-GCLU-Revision", ""),
            default_media_node or invite.headers.get("X-GCLU-Media-Node", ""),
        ),
    )
    ctx = CallContext(
        did=invite.ruri_did,
        ani=invite.ani,
        tenant=tenant,
        graph_id=graph_id,
        call_id=invite.call_id,
        headers=invite.headers,
    )

    if config_file:
        g = resolve_from_flat_file(config_file, ctx)
        tenant, graph_id, rev = g["tenant_id"], g["graph_id"], g["revision"]
    elif db_path:
        g = resolve_from_sqlite_db(db_path, ctx)
        tenant, graph_id, rev = g["tenant_id"], g["graph_id"], g["revision"]
    elif url_template:
        g = resolve_from_http(url_template, ctx)
        tenant, graph_id, rev = g["tenant_id"], g["graph_id"], g["revision"]

    if active_sessions.get(tenant, 0) >= max_per_tenant:
        if event_bus_emit:
            event_bus_emit("E_GCLU_ADMISSION", {"call_id": invite.call_id, "tenant": tenant, "allowed": False})
        raise RuntimeError(f"503 Admission limit exceeded for {tenant}")

    active_sessions[tenant] = active_sessions.get(tenant, 0) + 1
    if event_bus_emit:
        event_bus_emit("E_GCLU_ROUTE", {"call_id": invite.call_id, "tenant": tenant, "graph_id": graph_id, "revision": rev, "media": media})

    return RoutedSip(
        media_node=media,
        graph_id=graph_id,
        revision=rev,
        headers={
            "X-GCLU-Tenant": tenant,
            "X-GCLU-Graph": graph_id,
            "X-GCLU-Revision": rev,
        },
    )
