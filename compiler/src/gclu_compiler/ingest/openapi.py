from __future__ import annotations

from pathlib import Path
from typing import Dict
import yaml
from ..models.graph_ir import ActionDef


def import_openapi_actions(path: Path) -> Dict[str, ActionDef]:
    """Extract allowed HTTP business actions from an OpenAPI 3.x YAML/JSON file."""
    spec = yaml.safe_load(path.read_text(encoding="utf-8"))
    servers = spec.get("servers", [])
    base_url = servers[0].get("url", "https://api.example.local") if servers else "https://api.example.local"
    base_url = base_url.rstrip("/")

    actions: Dict[str, ActionDef] = {}
    for route, methods in spec.get("paths", {}).items():
        for method, op in methods.items():
            if method.lower() not in {"get", "post", "put", "patch", "delete"}:
                continue
            op_id = op.get("operationId") or f"act_{method.lower()}_{route.strip('/').replace('/', '_')}"
            req_entities = [
                p["name"]
                for p in op.get("parameters", [])
                if p.get("required") and p.get("in") in {"path", "query"}
            ]
            actions[op_id] = ActionDef(
                type="http_api",
                endpoint=f"{base_url}{route}",
                method=method.upper(),
                required_entities=req_entities,
                timeout_ms=int(op.get("x-gclu-timeout-ms", 2000)),
            )
    return actions
