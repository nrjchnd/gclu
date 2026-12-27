from __future__ import annotations

import ctypes
import json
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "jepa" / "src"))
sys.path.insert(0, str(ROOT / "benchmarks"))

from gclu_jepa.indexer import build_jepa_index
from gclu_jepa.server import create_server
from eval_baseline_accuracy import HELD_OUT_CASES


class RuntimeConfig(ctypes.Structure):
    _fields_ = [
        ("jepa_endpoint", ctypes.c_char_p),
        ("jepa_timeout_ms", ctypes.c_uint32),
        ("jepa_min_conf", ctypes.c_float),
        ("jepa_min_margin", ctypes.c_float),
    ]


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


def _load_lib(lib_path: Path) -> ctypes.CDLL:
    lib = ctypes.CDLL(str(lib_path))
    lib.gclu_engine_create.argtypes = [ctypes.POINTER(RuntimeConfig)]
    lib.gclu_engine_create.restype = ctypes.c_void_p
    lib.gclu_engine_load_graph_file.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.gclu_engine_load_graph_file.restype = ctypes.c_int
    lib.gclu_engine_destroy.argtypes = [ctypes.c_void_p]
    lib.gclu_session_start.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.gclu_session_start.restype = ctypes.c_void_p
    lib.gclu_session_step.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p, ctypes.POINTER(TurnResult)]
    lib.gclu_session_step.restype = ctypes.c_int
    lib.gclu_session_end.argtypes = [ctypes.c_void_p]
    return lib


def run_jepa_eval(lib_path: Path) -> dict:
    lib = _load_lib(lib_path)
    gpath = ROOT / "modules" / "examples" / "restaurant-booking.gclu.json"

    with tempfile.TemporaryDirectory() as tmp:
        idx_path = build_jepa_index(gpath, Path(tmp) / "restaurant-booking.jepa.json")
        srv = create_server("127.0.0.1", 0, [idx_path])
        port = srv.server_address[1]
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()

        try:
            cfg = RuntimeConfig(
                jepa_endpoint=f"http://127.0.0.1:{port}".encode("utf-8"),
                jepa_timeout_ms=50,
                jepa_min_conf=0.72,
                jepa_min_margin=0.15,
            )
            engine = lib.gclu_engine_create(ctypes.byref(cfg))
            assert lib.gclu_engine_load_graph_file(engine, str(gpath).encode("utf-8"), None) == 0

            matched = 0
            jepa_used = 0
            for utt, expected_node, _ in HELD_OUT_CASES:
                sess = lib.gclu_session_start(engine, b"demo-bistro", b"restaurant-booking", b"jepa-1")
                res = TurnResult()
                kind = 1 if utt in {"0", "1"} else 0
                assert lib.gclu_session_step(sess, kind, utt.encode("utf-8"), ctypes.byref(res)) == 0
                if res.current_node_id.decode("utf-8") == expected_node:
                    matched += 1
                if res.used_jepa_fallback == 1:
                    jepa_used += 1
                lib.gclu_session_end(sess)

            lib.gclu_engine_destroy(engine)
        finally:
            srv.shutdown()
            srv.server_close()

        # Fault-injection 1: slow predictor (> 50 ms deadline)
        slow_srv = create_server("127.0.0.1", 0, [idx_path], artificial_delay_ms=150)
        slow_port = slow_srv.server_address[1]
        threading.Thread(target=slow_srv.serve_forever, daemon=True).start()
        try:
            cfg_slow = RuntimeConfig(
                jepa_endpoint=f"http://127.0.0.1:{slow_port}".encode("utf-8"),
                jepa_timeout_ms=50,
                jepa_min_conf=0.72,
                jepa_min_margin=0.15,
            )
            eng_slow = lib.gclu_engine_create(ctypes.byref(cfg_slow))
            lib.gclu_engine_load_graph_file(eng_slow, str(gpath).encode("utf-8"), None)
            sess = lib.gclu_session_start(eng_slow, b"demo-bistro", b"restaurant-booking", b"slow-1")
            res = TurnResult()
            assert lib.gclu_session_step(sess, 0, b"can we grab a spot for dinner", ctypes.byref(res)) == 0
            assert res.used_jepa_fallback == 0
            assert res.current_node_id.decode("utf-8") == "n_greet"
            lib.gclu_session_end(sess)
            lib.gclu_engine_destroy(eng_slow)
        finally:
            slow_srv.shutdown()
            slow_srv.server_close()

        # Fault-injection 2: unavailable predictor (dead port)
        cfg_dead = RuntimeConfig(
            jepa_endpoint=f"http://127.0.0.1:{slow_port}".encode("utf-8"),
            jepa_timeout_ms=50,
            jepa_min_conf=0.72,
            jepa_min_margin=0.15,
        )
        eng_dead = lib.gclu_engine_create(ctypes.byref(cfg_dead))
        lib.gclu_engine_load_graph_file(eng_dead, str(gpath).encode("utf-8"), None)
        sess = lib.gclu_session_start(eng_dead, b"demo-bistro", b"restaurant-booking", b"dead-1")
        res = TurnResult()
        assert lib.gclu_session_step(sess, 0, b"can we grab a spot for dinner", ctypes.byref(res)) == 0
        assert res.used_jepa_fallback == 0
        lib.gclu_session_end(sess)
        lib.gclu_engine_destroy(eng_dead)

        # P8-08: OOD rejection test (unrelated speech must return 0 candidates)
        from gclu_jepa.predictor import JepaPredictor
        pred = JepaPredictor(min_raw_similarity=0.22)
        pred.load_index(idx_path)
        ood_cands = pred.predict("restaurant-booking", "quantum entanglement superconductor", ["n_collect_party_size", "n_escalate"])
        assert ood_cands == [], f"Expected OOD speech to be rejected, got {ood_cands}"

    return {
        "total": len(HELD_OUT_CASES),
        "jepa_matched": matched,
        "jepa_resolution_rate": round(matched / len(HELD_OUT_CASES), 3),
        "jepa_invocations_accepted": jepa_used,
        "fault_injection_timeout_passed": True,
        "fault_injection_unavailable_passed": True,
    }


if __name__ == "__main__":
    lib_file = Path("/tmp/jepa_core_build/libgclu_core.so")
    report = run_jepa_eval(lib_file)
    print(json.dumps(report, indent=2))
    assert report["jepa_matched"] > 7, "Expected JEPA to improve coverage over 7/10 baseline"
