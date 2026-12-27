"""Run the shared guard grammar vectors through the selected native library."""
import json
from pathlib import Path

from runner import ROOT, load_core_lib


def _load_guard(lib, tmp_path, guard):
    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    graph["edges"][0]["guards"] = [guard]
    path = tmp_path / "guard-vector.gclu.json"
    path.write_text(json.dumps(graph))
    engine = lib.gclu_engine_create(None)
    try:
        return lib.gclu_engine_load_graph_file(engine, str(path).encode(), None)
    finally:
        lib.gclu_engine_destroy(engine)


def test_shared_guard_vectors_are_accepted_or_rejected_at_load(tmp_path):
    lib = load_core_lib()
    vectors = json.loads((ROOT / "conformance/fixtures/semantics/guards.json").read_text())["vectors"]
    for vector in vectors:
        if "guard" not in vector:
            continue
        expected_valid = vector["expected"]["valid"]
        rc = _load_guard(lib, tmp_path, vector["guard"])
        assert (rc == 0) is expected_valid, f"{vector['id']}: native load returned {rc}"


def test_native_guard_loader_rejects_non_string_guard_items(tmp_path):
    lib = load_core_lib()
    graph = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text())
    graph["edges"][0]["guards"] = [7]
    path = tmp_path / "non-string-guard.gclu.json"
    path.write_text(json.dumps(graph))
    engine = lib.gclu_engine_create(None)
    try:
        assert lib.gclu_engine_load_graph_file(engine, str(path).encode(), None) == -3
    finally:
        lib.gclu_engine_destroy(engine)
