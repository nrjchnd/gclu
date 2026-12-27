from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "common"))
from gclu_config_resolver import (
    CallContext,
    resolve_from_flat_file,
    resolve_from_http,
    resolve_from_sqlite_db,
)


@dataclass
class DispatcherTarget:
    uri: str
    healthy: bool = True


class KamailioDispatcher:
    def __init__(self, targets: List[DispatcherTarget], evapi_emit: Optional[Callable[[str], None]] = None) -> None:
        self.targets = targets
        self._idx = 0
        self.evapi_emit = evapi_emit

    def select_next(self) -> str:
        n = len(self.targets)
        for _ in range(n):
            t = self.targets[self._idx % n]
            self._idx += 1
            if t.healthy:
                if self.evapi_emit:
                    self.evapi_emit(json.dumps({"event": "kamailio.dispatch", "target": t.uri}))
                return t.uri
        raise RuntimeError("503 No healthy media servers")

    def resolve_and_dispatch(
        self,
        ctx: CallContext,
        config_file: Optional[Path] = None,
        db_path: Optional[Path] = None,
        url_template: Optional[str] = None,
    ) -> dict:
        if config_file:
            g = resolve_from_flat_file(config_file, ctx)
        elif db_path:
            g = resolve_from_sqlite_db(db_path, ctx)
        elif url_template:
            g = resolve_from_http(url_template, ctx)
        else:
            raise ValueError("No configuration source supplied")

        target = self.select_next()
        payload = {
            "event": "kamailio.gclu_route",
            "target": target,
            "tenant_id": g["tenant_id"],
            "graph_id": g["graph_id"],
            "revision": g["revision"],
        }
        if self.evapi_emit:
            self.evapi_emit(json.dumps(payload))
        return payload
