from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(ROOT / "modules" / "common"))

from gclu_config_resolver import CallContext
from livekit_gclu_worker import run_livekit_room_turns


def test_livekit_worker_restaurant_booking_with_config_and_room_bus(tmp_path: Path) -> None:
    candidates = [
        ROOT / "modules" / "core" / "build" / "libgclu_core.so",
        ROOT / "modules" / "core" / "build" / "gclu_core.dll",
        Path("/tmp/p7_core_build/libgclu_core.so"),
    ]
    lib = next((c for c in candidates if c.exists()), candidates[0])
    gpath = ROOT / "modules" / "examples" / "restaurant-booking.gclu.json"

    cfg = tmp_path / "lk_routes.json"
    cfg.write_text(json.dumps({"routes": {"demo-bistro": str(gpath)}}), encoding="utf-8")
    room_events: list[tuple[str, dict]] = []

    visited = run_livekit_room_turns(
        lib,
        [(2, "session.start"), (0, "book a table"), (0, "eight"), (0, "eight"), (1, "1")],
        ctx=CallContext(tenant="demo-bistro", call_id="lk-room-1"),
        config_file=cfg,
        publish_room_event=lambda topic, ev: room_events.append((topic, ev)),
    )
    assert visited == ["n_greet", "n_collect_party_size", "n_collect_time", "n_confirm_booking", "n_exec_book", "n_done"]
    assert len(room_events) == 6
    assert room_events[-1][0] == "gclu.events"
