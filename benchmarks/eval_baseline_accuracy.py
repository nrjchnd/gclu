from __future__ import annotations

import ctypes
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPILER_SRC = ROOT / "compiler" / "src"
if str(COMPILER_SRC) not in sys.path:
    sys.path.insert(0, str(COMPILER_SRC))
from gclu_runtime import TurnResult, load_core_lib

# Held-out utterance set mixing direct, contextual, and indirect/paraphrased inputs
HELD_OUT_CASES = [
    ("book a table", "n_collect_party_size", True),
    ("make a reservation", "n_collect_party_size", True),
    ("can we grab a spot for dinner tonight", "n_collect_party_size", False),  # indirect -> needs JEPA
    ("eight", "n_collect_party_size", False),  # out-of-context at entry
    ("reception or someone at the front desk please", "n_escalate", False),  # indirect -> needs JEPA
    ("host", "n_escalate", True),
    ("operator", "n_escalate", True),
    ("1", "n_collect_party_size", True),
    ("0", "n_escalate", True),
    ("table for a few of us around eight", "n_collect_party_size", False),  # indirect -> needs JEPA
]


def evaluate_baseline(lib_path: Path | None = None) -> dict:
    lib = load_core_lib(lib_path)

    gpath = ROOT / "modules" / "examples" / "restaurant-booking.gclu.json"
    engine = lib.gclu_engine_create(None)
    lib.gclu_engine_load_graph_file(engine, str(gpath).encode("utf-8"), None)

    direct_matched = 0
    for utt, expected_node, _ in HELD_OUT_CASES:
        sess = lib.gclu_session_start(engine, b"demo-bistro", b"restaurant-booking", b"acc-1")
        res = TurnResult()
        kind = 1 if utt in {"0", "1"} else 0
        lib.gclu_session_step(sess, kind, utt.encode("utf-8"), ctypes.byref(res))
        if res.current_node_id.decode("utf-8") == expected_node:
            direct_matched += 1
        lib.gclu_session_end(sess)

    lib.gclu_engine_destroy(engine)
    return {
        "total": len(HELD_OUT_CASES),
        "direct_matched": direct_matched,
        "direct_resolution_rate": round(direct_matched / len(HELD_OUT_CASES), 3),
    }


if __name__ == "__main__":
    print(json.dumps(evaluate_baseline(), indent=2))
