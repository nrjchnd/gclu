from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(ROOT / "modules" / "common"))

from gclu_config_resolver import CallContext
from kamailio_gclu_policy import DispatcherTarget, KamailioDispatcher


def test_kamailio_dispatcher_evapi_and_db_config(tmp_path: Path) -> None:
    evapi_events: list[dict] = []
    disp = KamailioDispatcher(
        [
            DispatcherTarget("sip:ast-01:5060", healthy=False),
            DispatcherTarget("sip:fs-01:5060", healthy=True),
            DispatcherTarget("sip:lk-sip:5060", healthy=True),
        ],
        evapi_emit=lambda raw: evapi_events.append(json.loads(raw)),
    )

    db = tmp_path / "kamailio_gclu.db"
    gpath = ROOT / "modules" / "examples" / "order-status-ivr.gclu.json"
    conn = sqlite3.connect(str(db))
    conn.execute("CREATE TABLE gclu_routes (did TEXT, tenant TEXT, graph_json TEXT)")
    conn.execute("INSERT INTO gclu_routes VALUES (?, ?, ?)", ("+61390002222", "demo-retail", gpath.read_text(encoding="utf-8")))
    conn.commit()
    conn.close()

    res = disp.resolve_and_dispatch(CallContext(did="+61390002222", tenant="demo-retail"), db_path=db)
    assert res["target"] == "sip:fs-01:5060"
    assert res["graph_id"] == "order-status-ivr"
    assert any(e["event"] == "kamailio.gclu_route" for e in evapi_events)
