from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import sys
import tempfile
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]

KIND_MAP = {"speech": 0, "dtmf": 1, "event": 2}
OUTCOME_MAP = {0: "continue", 1: "action", 2: "transfer", 3: "terminal", -1: "error"}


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


@dataclass
class CaseResult:
    fixture_id: str
    kind: str
    passed: bool
    details: str


def load_core_lib(lib_path: Optional[Path] = None) -> ctypes.CDLL:
    candidates = [lib_path] if lib_path else [
        ROOT / "modules" / "core" / "build" / "gclu_core.dll",
        ROOT / "modules" / "core" / "build" / "libgclu_core.so",
        ROOT / "modules" / "core" / "build" / "libgclu_core.dylib",
    ]
    for c in candidates:
        if c and c.exists():
            lib = ctypes.CDLL(str(c))
            lib.gclu_engine_create.argtypes = [ctypes.c_void_p]
            lib.gclu_engine_create.restype = ctypes.c_void_p
            lib.gclu_engine_load_graph_file.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
            lib.gclu_engine_load_graph_file.restype = ctypes.c_int
            lib.gclu_engine_destroy.argtypes = [ctypes.c_void_p]
            lib.gclu_session_start.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p]
            lib.gclu_session_start.restype = ctypes.c_void_p
            lib.gclu_session_step.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p, ctypes.POINTER(TurnResult)]
            lib.gclu_session_step.restype = ctypes.c_int
            lib.gclu_session_action_result.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p, ctypes.POINTER(TurnResult)]
            lib.gclu_session_action_result.restype = ctypes.c_int
            lib.gclu_session_get_revision.argtypes = [ctypes.c_void_p]
            lib.gclu_session_get_revision.restype = ctypes.c_char_p
            lib.gclu_session_get_entity.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
            lib.gclu_session_get_entity.restype = ctypes.c_char_p
            lib.gclu_session_end.argtypes = [ctypes.c_void_p]
            return lib
    raise FileNotFoundError("libgclu_core shared library not found")


def run_golden_conversation(lib: ctypes.CDLL, fixture: dict) -> CaseResult:
    fid = fixture["fixture_id"]
    if "turns" not in fixture:
        return run_revision_pinning(lib, fixture)

    gpath = ROOT / fixture["graph_file"]
    digest = hashlib.sha256(gpath.read_bytes()).hexdigest() if fixture.get("verify_sha256") else None
    engine = lib.gclu_engine_create(None)
    try:
        rc = lib.gclu_engine_load_graph_file(
            engine,
            str(gpath).encode("utf-8"),
            digest.encode("utf-8") if digest else None,
        )
        if rc != 0:
            return CaseResult(fid, "golden", False, f"load_graph_file failed (rc={rc})")

        sess = lib.gclu_session_start(
            engine,
            fixture["tenant_id"].encode("utf-8"),
            fixture["graph_id"].encode("utf-8"),
            f"conf-{fid}".encode("utf-8"),
        )
        if not sess:
            return CaseResult(fid, "golden", False, "gclu_session_start returned NULL")

        try:
            res = TurnResult()
            for idx, turn in enumerate(fixture["turns"]):
                rc = lib.gclu_session_step(sess, KIND_MAP[turn["kind"]], turn["input"].encode("utf-8"), ctypes.byref(res))
                if rc != 0:
                    return CaseResult(fid, "golden", False, f"turn {idx} step failed (rc={rc})")
                node_id = res.current_node_id.decode("utf-8")
                outcome = OUTCOME_MAP[res.outcome]
                if node_id != turn["expect_node"] or outcome != turn["expect_outcome"]:
                    return CaseResult(
                        fid, "golden", False,
                        f"turn {idx}: expected ({turn['expect_outcome']}, {turn['expect_node']}), got ({outcome}, {node_id})"
                    )
                if "expect_action_id" in turn:
                    act = res.action_id.decode("utf-8") if res.action_id else None
                    if act != turn["expect_action_id"]:
                        return CaseResult(fid, "golden", False, f"turn {idx}: expected action {turn['expect_action_id']}, got {act}")
                if "expect_transfer_target" in turn:
                    tgt = res.transfer_target.decode("utf-8") if res.transfer_target else None
                    if tgt != turn["expect_transfer_target"]:
                        return CaseResult(fid, "golden", False, f"turn {idx}: expected transfer {turn['expect_transfer_target']}, got {tgt}")
                for ek, ev in turn.get("expect_entities", {}).items():
                    got = lib.gclu_session_get_entity(sess, ek.encode("utf-8"))
                    got_str = got.decode("utf-8") if got else None
                    if got_str != ev:
                        return CaseResult(fid, "golden", False, f"turn {idx}: entity {ek} expected {ev}, got {got_str}")

                if "action_result" in turn:
                    ar = turn["action_result"]
                    rc = lib.gclu_session_action_result(
                        sess, 1 if ar["success"] else 0, ar["payload"].encode("utf-8"), ctypes.byref(res)
                    )
                    if rc != 0:
                        return CaseResult(fid, "golden", False, f"turn {idx} action_result failed (rc={rc})")
                    node_id = res.current_node_id.decode("utf-8")
                    outcome = OUTCOME_MAP[res.outcome]
                    if node_id != ar["expect_node"] or outcome != ar["expect_outcome"]:
                        return CaseResult(
                            fid, "golden", False,
                            f"turn {idx} action_result: expected ({ar['expect_outcome']}, {ar['expect_node']}), got ({outcome}, {node_id})"
                        )
                    if "expect_response_contains" in ar:
                        rtxt = res.response_text.decode("utf-8") if res.response_text else ""
                        if ar["expect_response_contains"] not in rtxt:
                            return CaseResult(fid, "golden", False, f"turn {idx}: response '{rtxt}' missing '{ar['expect_response_contains']}'")
            return CaseResult(fid, "golden", True, f"All {len(fixture['turns'])} turns matched")
        finally:
            lib.gclu_session_end(sess)
    finally:
        lib.gclu_engine_destroy(engine)


def run_revision_pinning(lib: ctypes.CDLL, fixture: dict) -> CaseResult:
    fid = fixture["fixture_id"]
    gpath = ROOT / fixture["graph_file"]
    data = json.loads(gpath.read_text(encoding="utf-8"))
    data["revision"] = fixture["updated_revision"]

    engine = lib.gclu_engine_create(None)
    with tempfile.NamedTemporaryFile("w", suffix=".gclu.json", delete=False, encoding="utf-8") as tmp:
        tmp.write(json.dumps(data))
        tmp_path = Path(tmp.name)

    try:
        assert lib.gclu_engine_load_graph_file(engine, str(gpath).encode("utf-8"), None) == 0
        s1 = lib.gclu_session_start(engine, fixture["tenant_id"].encode("utf-8"), fixture["graph_id"].encode("utf-8"), b"rev-1")
        assert lib.gclu_engine_load_graph_file(engine, str(tmp_path).encode("utf-8"), None) == 0
        s2 = lib.gclu_session_start(engine, fixture["tenant_id"].encode("utf-8"), fixture["graph_id"].encode("utf-8"), b"rev-2")
        try:
            r1 = lib.gclu_session_get_revision(s1).decode("utf-8")
            r2 = lib.gclu_session_get_revision(s2).decode("utf-8")
            if r1 != fixture["initial_revision"] or r2 != fixture["updated_revision"]:
                return CaseResult(fid, "golden", False, f"Expected ({fixture['initial_revision']}, {fixture['updated_revision']}), got ({r1}, {r2})")
            return CaseResult(fid, "golden", True, f"Session 1 pinned to {r1}; session 2 on {r2}")
        finally:
            lib.gclu_session_end(s1)
            lib.gclu_session_end(s2)
    finally:
        lib.gclu_engine_destroy(engine)
        tmp_path.unlink(missing_ok=True)


def run_negative_fixture(lib: ctypes.CDLL, fixture: dict) -> List[CaseResult]:
    results: List[CaseResult] = []
    for case in fixture["cases"]:
        name = case["name"]
        ctype = case["type"]
        engine = lib.gclu_engine_create(None)
        try:
            if ctype == "bad_sha256":
                gpath = ROOT / case["graph_file"]
                rc = lib.gclu_engine_load_graph_file(engine, str(gpath).encode("utf-8"), b"0" * 64)
                results.append(CaseResult(name, "negative", rc != 0, f"load_graph_file returned rc={rc}"))
            elif ctype == "malformed_json":
                with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tmp:
                    tmp.write("{not valid json")
                    tpath = Path(tmp.name)
                try:
                    rc = lib.gclu_engine_load_graph_file(engine, str(tpath).encode("utf-8"), None)
                    results.append(CaseResult(name, "negative", rc != 0, f"malformed JSON returned rc={rc}"))
                finally:
                    tpath.unlink(missing_ok=True)
            elif ctype == "unknown_tenant":
                gpath = ROOT / case["graph_file"]
                lib.gclu_engine_load_graph_file(engine, str(gpath).encode("utf-8"), None)
                sess = lib.gclu_session_start(engine, b"unknown-tenant", b"restaurant-booking", b"neg-1")
                results.append(CaseResult(name, "negative", sess is None, "unknown tenant returned NULL session"))
        finally:
            lib.gclu_engine_destroy(engine)
    return results


def run_suite(report_dir: Optional[Path] = None) -> List[CaseResult]:
    lib = load_core_lib()
    results: List[CaseResult] = []

    for f in sorted((ROOT / "conformance" / "fixtures" / "golden").glob("*.json")):
        results.append(run_golden_conversation(lib, json.loads(f.read_text(encoding="utf-8"))))
    for f in sorted((ROOT / "conformance" / "fixtures" / "negative").glob("*.json")):
        results.extend(run_negative_fixture(lib, json.loads(f.read_text(encoding="utf-8"))))

    if report_dir:
        report_dir.mkdir(parents=True, exist_ok=True)
        (report_dir / "baseline-report.json").write_text(
            json.dumps([asdict(r) for r in results], indent=2) + "\n", encoding="utf-8"
        )
        lines = [
            "# GCLU Baseline Conformance Report",
            "",
            f"- **Runtime**: `libgclu_core`",
            f"- **Total Cases**: {len(results)}",
            f"- **Passed**: {sum(1 for r in results if r.passed)}/{len(results)}",
            "",
            "| Case | Kind | Status | Details |",
            "|---|---|---|---|",
        ]
        for r in results:
            lines.append(f"| `{r.fixture_id}` | {r.kind} | {'PASS' if r.passed else 'FAIL'} | {r.details} |")
        (report_dir / "baseline-report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="GCLU Cross-Implementation Conformance Runner")
    parser.add_argument("--report-dir", type=Path, default=ROOT / "conformance" / "reports")
    parser.add_argument("--runtime", choices=["core", "livekit", "asterisk"], default="core")
    args = parser.parse_args()

    results = run_suite(args.report_dir)
    for r in results:
        status = "PASS" if r.passed else "FAIL"
        print(f"[{status}] ({args.runtime}/{r.kind}) {r.fixture_id}: {r.details}")
    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
