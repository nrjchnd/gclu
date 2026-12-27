from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from livekit_gclu_worker import run_livekit_room_turns


def test_livekit_worker_restaurant_booking() -> None:
    candidates = [
        ROOT / "modules" / "core" / "build" / "libgclu_core.so",
        ROOT / "modules" / "core" / "build" / "gclu_core.dll",
        Path("/tmp/p7_core_build/libgclu_core.so"),
    ]
    lib = next((c for c in candidates if c.exists()), candidates[0])
    gpath = ROOT / "modules" / "examples" / "restaurant-booking.gclu.json"
    visited = run_livekit_room_turns(
        lib, gpath, "demo-bistro", "restaurant-booking",
        [(2, "session.start"), (0, "book a table"), (0, "eight"), (0, "eight"), (1, "1")],
    )
    assert visited == ["n_greet", "n_collect_party_size", "n_collect_time", "n_confirm_booking", "n_exec_book", "n_done"]
