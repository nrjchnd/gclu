from __future__ import annotations

import json
import sqlite3
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional


@dataclass
class CallContext:
    did: str = ""
    ani: str = ""
    tenant: str = ""
    graph_id: str = ""
    call_id: str = ""
    headers: Dict[str, str] = field(default_factory=dict)


def expand_template(template: str, ctx: CallContext) -> str:
    is_url = template.startswith("http://") or template.startswith("https://")
    enc = (lambda v: urllib.parse.quote(v, safe="")) if is_url else (lambda v: v)
    out = (
        template.replace("{did}", enc(ctx.did))
        .replace("{ani}", enc(ctx.ani))
        .replace("{tenant}", enc(ctx.tenant))
        .replace("{graph}", enc(ctx.graph_id))
        .replace("{call_id}", enc(ctx.call_id))
    )
    for k, v in ctx.headers.items():
        out = out.replace(f"{{header.{k}}}", enc(v))
    return out


def resolve_from_flat_file(config_path: Path, ctx: CallContext) -> dict:
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    routes = cfg.get("routes", {})
    target = routes.get(ctx.did) or routes.get(ctx.tenant) or routes.get("default") or cfg.get("graph_path")
    if not target:
        raise KeyError(f"No route for did={ctx.did} tenant={ctx.tenant}")
    resolved = Path(expand_template(target, ctx))
    return json.loads(resolved.read_text(encoding="utf-8"))


def resolve_from_sqlite_db(db_path: Path, ctx: CallContext) -> dict:
    conn = sqlite3.connect(str(db_path))
    try:
        cur = conn.execute(
            "SELECT graph_json FROM gclu_routes WHERE did = ? OR tenant = ? ORDER BY did = ? DESC LIMIT 1",
            (ctx.did, ctx.tenant, ctx.did),
        )
        row = cur.fetchone()
        if not row:
            raise KeyError(f"No DB route for did={ctx.did} tenant={ctx.tenant}")
        return json.loads(row[0])
    finally:
        conn.close()


def resolve_from_http(url_template: str, ctx: CallContext, timeout_s: float = 2.0) -> dict:
    url = expand_template(url_template, ctx)
    req = urllib.request.Request(url, headers={k: v for k, v in ctx.headers.items()})
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode("utf-8"))
