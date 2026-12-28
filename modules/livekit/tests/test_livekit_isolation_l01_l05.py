"""Tests for LiveKit participant grant binding and revision isolation (L01, L02, L05)."""
import json
import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[3]
LK_SRC = ROOT / "modules" / "livekit" / "src"
COMMON = ROOT / "modules" / "common"
for p in (LK_SRC, COMMON):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from gclu_config_resolver import CallContext
from livekit_gclu_worker import run_livekit_room_turns


def test_livekit_unauthorized_tenant_creates_no_session_l01():
    gpath = ROOT / "modules/examples/order-status-ivr.gclu.json"
    ctx = CallContext(call_id="lk-unauth", tenant="wrong-tenant", graph_id="order-status-ivr")
    with pytest.raises(ValueError, match="identity_conflict"):
        run_livekit_room_turns(None, [(2, "session.start")], ctx, graph_path=gpath)


def test_livekit_missing_dispatcher_never_confirms_action_l05():
    gpath = ROOT / "modules/examples/order-status-ivr.gclu.json"
    ctx = CallContext(call_id="lk-no-disp", tenant="demo-retail", graph_id="order-status-ivr")
    visited = run_livekit_room_turns(
        None,
        [(2, "session.start"), (1, "123456")],
        ctx,
        graph_path=gpath,
        action_dispatcher=None,
    )
    # Missing dispatcher routes to n_not_found, never n_report_status
    assert visited[-1] == "n_not_found"
