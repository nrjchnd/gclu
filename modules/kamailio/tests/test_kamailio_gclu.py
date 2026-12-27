from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from kamailio_gclu_policy import DispatcherTarget, KamailioDispatcher


def test_kamailio_dispatcher_failover() -> None:
    disp = KamailioDispatcher([
        DispatcherTarget("sip:ast-01:5060", healthy=False),
        DispatcherTarget("sip:fs-01:5060", healthy=True),
        DispatcherTarget("sip:lk-sip:5060", healthy=True),
    ])
    assert disp.select_next() == "sip:fs-01:5060"
    assert disp.select_next() == "sip:lk-sip:5060"
