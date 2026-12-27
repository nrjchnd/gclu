from __future__ import annotations

import ctypes
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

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


def evaluate_baseline(lib_path: Path) -> dict:
    lib = ctypes.CDLL(str(lib_path))

    class TurnResult(ctypes.Structure):
        _fields_ = [
            ("outcome", ctypes.c_int),
            ("current_node_id", ctypes.c_char_p),
            ("response_text", ctypes.c_char_p),
            ("audio_ref", ctypes.c_char_p),
            ("action_id", ctypes.c_char_p),
            ("transfer_target", ctypes.c_char_p),
            ("barge_in", ctypes.c_int),
            ("used_jepa_fallback", ctypes.c_int),
        ]

    lib.gclu_engine_create.argtypes = [ctypes.c_void_p]
    lib.gclu_engine_create.restype = ctypes.c_void_p
    lib.gclu_engine_load_graph_file.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.gclu_engine_load_graph_file.restype = ctypes.c_int
    lib.gclu_engine_destroy.argtypes = [ctypes.c_void_p]
    lib.gclu_session_start.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.gclu_session_start.restype = ctypes.c_void_p
    lib.gclu_session_step.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p, ctypes.POINTER(TurnResult)]
    lib.gclu_session_step.restype = ctypes.c_int
    lib.gclu_session_end.argtypes = [ctypes.c_void_p]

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
    lib_file = Path("/tmp/bench_build/gclu_core_build/libgclu_core.so")
    if not lib_file.exists():
        lib_file = ROOT / "modules" / "core" / "build" / "gclu_core.dll"
    print(json.dumps(evaluate_baseline(lib_file), indent=2))
