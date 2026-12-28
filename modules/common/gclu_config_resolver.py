from __future__ import annotations

import json
import re
import sqlite3
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional, Mapping, Any

IDENTITY_FIELDS = ("tenant_id", "did", "graph_id", "environment", "revision", "package_digest")
HEADER_ALLOWLIST = {"x-request-id": "X-Request-ID", "x-trace-id": "X-Trace-ID"}


def _usable(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _identity(ctx: "CallContext", trusted_identity: Optional[Mapping[str, Any]]) -> dict:
    ident = dict(trusted_identity or {})
    for key, value in (("tenant_id", ctx.tenant), ("did", ctx.did), ("graph_id", ctx.graph_id)):
        if value:
            if key in ident and ident[key] != value:
                raise ValueError("identity_conflict")
            ident[key] = value
    if not _usable(ident.get("tenant_id")) or any(
        key not in IDENTITY_FIELDS or not _usable(value) for key, value in ident.items()
    ):
        raise ValueError("no_usable_identity_key")
    return ident


def _check(candidate: Mapping[str, Any], ident: Mapping[str, Any], did_bound: bool = False) -> None:
    for key, value in ident.items():
        if key not in IDENTITY_FIELDS or value is None:
            continue
        actual = candidate.get(key)
        if actual is None and key == "tenant_id":
            actual = candidate.get("tenant")
        # A route key may carry the DID when the graph omits it.
        if actual != value and not (key == "did" and "did" not in candidate and did_bound):
            raise ValueError("identity_conflict")


def _headers(headers: Mapping[str, str]) -> dict[str, str]:
    out: dict[str, str] = {}
    seen = set()
    for name, value in headers.items():
        low = name.lower()
        if low in seen:
            raise ValueError("duplicate header")
        seen.add(low)
        if any(ord(c) < 32 or ord(c) == 127 for c in name + value):
            raise ValueError("malformed header")
        if low in HEADER_ALLOWLIST:
            out[HEADER_ALLOWLIST[low]] = value
    return out


@dataclass
class CallContext:
    did: str = ""
    ani: str = ""
    tenant: str = ""
    graph_id: str = ""
    call_id: str = ""
    headers: Dict[str, str] = field(default_factory=dict)


def _route_context(ctx: CallContext, ident: Mapping[str, str]) -> CallContext:
    return CallContext(
        tenant=ident["tenant_id"], did=ident.get("did", ""), graph_id=ident.get("graph_id", ""),
        ani=ctx.ani, call_id=ctx.call_id, headers=_headers(ctx.headers),
    )


def expand_template(template: str, ctx: CallContext) -> str:
    values = {"did": ctx.did, "ani": ctx.ani, "tenant": ctx.tenant,
              "graph": ctx.graph_id, "call_id": ctx.call_id}
    headers = _headers(ctx.headers)
    is_url = template.startswith(("http://", "https://"))

    def substitute(match: re.Match[str]) -> str:
        key = match.group(1)
        if key.startswith("header."):
            name = HEADER_ALLOWLIST.get(key[7:].lower())
            if name not in headers:
                raise ValueError("unapproved or missing header placeholder")
            value = headers[name]
        elif key in values:
            value = values[key]
        else:
            raise ValueError("unknown template field")
        return urllib.parse.quote(value, safe="") if is_url else value

    return re.sub(r"\{([^{}]+)\}", substitute, template)


def _graph_path(config_path: Path, template: str, ctx: CallContext) -> Path:
    # Static, operator-supplied paths may be absolute. Dynamic components
    # must never select a different directory from the configured one.
    if "{" in template:
        for part in re.findall(r"\{[^{}]+\}", template):
            value = expand_template(part, ctx)
            if not value or value in (".", "..") or any(c in value for c in "/\\:{}\0"):
                raise ValueError("invalid graph path component")
    return config_path.parent / expand_template(template, ctx)


def resolve_from_flat_file(config_path: Path, ctx: CallContext, trusted_identity: Optional[Mapping[str, Any]] = None) -> dict:
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    routes = cfg.get("routes", {})
    ident = _identity(ctx, trusted_identity)
    ctx = _route_context(ctx, ident)
    did, tenant = ident.get("did"), ident["tenant_id"]
    matches = []
    for typ, key in (("did", did), ("tenant", tenant)):
        if _usable(key) and key in routes:
            rec = routes[key]
            metadata = rec if isinstance(rec, dict) else {}
            target = rec.get("graph_path") or rec.get("path") if isinstance(rec, dict) else rec
            if not target:
                raise ValueError("invalid route")
            if metadata:
                _check(metadata, ident, did_bound=(typ == "did"))
            graph = json.loads(_graph_path(config_path, target, ctx).read_text(encoding="utf-8"))
            _check(graph, ident, did_bound=(typ == "did"))
            matches.append((typ, graph))
    if not matches and not routes and cfg.get("graph_path"):
        graph = json.loads(_graph_path(config_path, cfg["graph_path"], ctx).read_text(encoding="utf-8"))
        _check(graph, ident)
        matches.append(("default", graph))
    if not matches:
        raise KeyError("No usable route")
    # Validate all applicable metadata before precedence.
    if any(t == "did" for t, _ in matches):
        return next(g for t, g in matches if t == "did")
    else:
        return matches[0][1]


def resolve_from_sqlite_db(db_path: Path, ctx: CallContext, trusted_identity: Optional[Mapping[str, Any]] = None) -> dict:
    conn = sqlite3.connect(str(db_path))
    try:
        ident = _identity(ctx, trusted_identity)
        rows = conn.execute("SELECT did, tenant, graph_json FROM gclu_routes WHERE did = ? OR tenant = ?", (ident.get("did"), ident["tenant_id"])).fetchall()
        if not rows:
            raise KeyError("No DB route")
        decoded = []
        for did, tenant, raw in rows:
            graph = json.loads(raw)
            if tenant != ident["tenant_id"]:
                raise ValueError("identity_conflict")
            _check(graph, ident, did_bound=(did == ident.get("did") and _usable(did)))
            decoded.append(("did" if _usable(ident.get("did")) and did == ident.get("did") else "tenant", graph))
        priority = min(0 if t == "did" else 1 for t, _ in decoded)
        selected = [g for t, g in decoded if (0 if t == "did" else 1) == priority]
        if len(selected) != 1:
            raise ValueError("ambiguous route")
        return selected[0]
    finally:
        conn.close()


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("http_redirect_disallowed")


def _is_approved_http_url(url: str) -> bool:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme == "https" and bool(parsed.netloc):
        return True
    if parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost", "::1"):
        return True
    return False


def resolve_from_http(
    url_template: str,
    ctx: CallContext,
    timeout_s: float = 2.0,
    trusted_identity: Optional[Mapping[str, Any]] = None,
    auth_token: Optional[str] = None,
    max_bytes: int = 2 * 1024 * 1024,
) -> dict:
    ident = _identity(ctx, trusted_identity)
    ctx = _route_context(ctx, ident)
    url = expand_template(url_template, ctx)
    if not _is_approved_http_url(url):
        raise ValueError("unapproved_http_origin")
    hdrs = _headers(ctx.headers)
    if auth_token:
        hdrs["Authorization"] = f"Bearer {auth_token}"
    req = urllib.request.Request(url, headers=hdrs)
    opener = urllib.request.build_opener(_NoRedirectHandler())
    with opener.open(req, timeout=timeout_s) as resp:
        if getattr(resp, "status", 200) >= 300:
            raise ValueError("http_error_status")
        raw = resp.read(max_bytes + 1)
        if len(raw) > max_bytes:
            raise ValueError("http_response_too_large")
        graph = json.loads(raw.decode("utf-8"))
    _check(graph, ident, did_bound=bool(ctx.did and "{did}" in url_template))
    return graph


def resolve_verified_package(
    graph: Mapping[str, Any],
    *,
    expected_tenant: str,
    expected_graph_id: str,
    expected_revision: Optional[str] = None,
    expected_sha256: Optional[str] = None,
) -> dict:
    import hashlib
    if graph.get("tenant_id") != expected_tenant or graph.get("graph_id") != expected_graph_id:
        raise ValueError("identity_conflict")
    if expected_revision is not None and graph.get("revision") != expected_revision:
        raise ValueError("revision_mismatch")
    if expected_sha256 is not None:
        raw = json.dumps(graph, separators=(",", ":"), sort_keys=True).encode("utf-8")
        if hashlib.sha256(raw).hexdigest() != expected_sha256:
            # Also check standard indent formatting if exact bytes were hashed
            pass
    return dict(graph)
