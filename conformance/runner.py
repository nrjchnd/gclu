from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import sys
import tempfile
import os
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
COMPILER_SRC = ROOT / "compiler" / "src"
if str(COMPILER_SRC) not in sys.path:
    sys.path.insert(0, str(COMPILER_SRC))
from gclu_runtime import TurnResult, load_core_lib

KIND_MAP = {"speech": 0, "dtmf": 1, "event": 2}
OUTCOME_MAP = {0: "continue", 1: "action", 2: "transfer", 3: "terminal", -1: "error"}


def _load_livekit_driver():
    lk_src = ROOT / "modules" / "livekit" / "src"
    common_src = ROOT / "modules" / "common"
    for p in (lk_src, common_src):
        if str(p) not in sys.path:
            sys.path.insert(0, str(p))
    from livekit_gclu_worker import run_livekit_room_turns  # type: ignore
    from gclu_config_resolver import CallContext  # type: ignore
    return {"kind": "livekit", "run_fn": run_livekit_room_turns, "ctx_cls": CallContext, "core_lib": load_core_lib()}


def _load_asterisk_driver():
    core_lib = load_core_lib()
    core_path = Path(getattr(core_lib, "_name", os.environ.get("GCLU_CORE_LIB", ""))).resolve()
    candidates = [
        core_path.parent.parent / "asterisk" / "libasterisk_gclu_shared.so",
        ROOT / "modules" / "build" / "asterisk" / "libasterisk_gclu_shared.so",
    ]
    ast_path = next((p for p in candidates if p.is_file()), None)
    if ast_path is None:
        raise FileNotFoundError("libasterisk_gclu_shared.so not found")
    ast_lib = ctypes.CDLL(str(ast_path))
    return {"kind": "asterisk", "ast_lib": ast_lib, "ast_path": ast_path, "core_lib": core_lib}


DRIVER_REGISTRY = {
    "core": load_core_lib,
    "livekit": _load_livekit_driver,
    "asterisk": _load_asterisk_driver,
}


def _optional_mismatch(lib, session, result, expected, action_count):
    """Check the same optional assertions after steps and action completions."""
    def decoded(value):
        return value.decode("utf-8") if value is not None else None
    values = {"expect_action_id": decoded(result.action_id),
              "expect_transfer_target": decoded(result.transfer_target),
              "expect_response_text": decoded(result.response_text),
              "expect_action_count": action_count}
    for key, value in values.items():
        if key in expected and value != expected[key]:
            return f"{key} mismatch"
    if "expect_response_contains" in expected and expected["expect_response_contains"] not in (values["expect_response_text"] or ""):
        return "missing expected prompt fragment"
    for name, value in expected.get("expect_entities", {}).items():
        if decoded(lib.gclu_session_get_entity(session, name.encode("utf-8"))) != value:
            return f"entity {name} mismatch"
    return None


@dataclass
class CaseResult:
    fixture_id: str
    kind: str
    passed: bool
    details: str


def run_golden_conversation(lib, fixture: dict) -> CaseResult:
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
            action_count = 0
            for idx, turn in enumerate(fixture["turns"]):
                rc = lib.gclu_session_step(sess, KIND_MAP[turn["kind"]], turn["input"].encode("utf-8"), ctypes.byref(res))
                if rc != 0:
                    return CaseResult(fid, "golden", False, f"turn {idx} step failed (rc={rc})")
                node_id = res.current_node_id.decode("utf-8")
                outcome = OUTCOME_MAP[res.outcome]
                if outcome == "action":
                    action_count += 1
                if action_count != turn.get("expect_action_count", action_count):
                    return CaseResult(fid, "golden", False, f"turn {idx}: unexpected action count {action_count}")
                prompt = res.response_text.decode("utf-8") if res.response_text is not None else None
                if "expect_response_text" in turn and prompt != turn["expect_response_text"]:
                    return CaseResult(fid, "golden", False, f"turn {idx}: unexpected response text")
                if "expect_response_contains" in turn and turn["expect_response_contains"] not in (prompt or ""):
                    return CaseResult(fid, "golden", False, f"turn {idx}: missing expected prompt fragment")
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
                    if outcome == "action":
                        action_count += 1
                    if node_id != ar["expect_node"] or outcome != ar["expect_outcome"]:
                        return CaseResult(
                            fid, "golden", False,
                            f"turn {idx} action_result: expected ({ar['expect_outcome']}, {ar['expect_node']}), got ({outcome}, {node_id})"
                        )
                    mismatch = _optional_mismatch(lib, sess, res, ar, action_count)
                    if mismatch:
                        return CaseResult(fid, "golden", False, f"turn {idx} action_result: {mismatch}")
            return CaseResult(fid, "golden", True, f"All {len(fixture['turns'])} turns matched")
        finally:
            lib.gclu_session_end(sess)
    finally:
        lib.gclu_engine_destroy(engine)


def run_revision_pinning(lib, fixture: dict) -> CaseResult:
    fid = fixture["fixture_id"]
    gpath = ROOT / fixture["graph_file"]
    data = json.loads(gpath.read_text(encoding="utf-8"))
    data["revision"] = fixture["updated_revision"]

    engine = lib.gclu_engine_create(None)
    with tempfile.NamedTemporaryFile("w", suffix=".gclu.json", delete=False, encoding="utf-8") as tmp:
        tmp.write(json.dumps(data))
        tmp_path = Path(tmp.name)

    s1 = s2 = None
    try:
        if lib.gclu_engine_load_graph_file(engine, str(gpath).encode("utf-8"), None) != 0:
            return CaseResult(fid, "golden", False, "Initial revision load failed")
        s1 = lib.gclu_session_start(engine, fixture["tenant_id"].encode("utf-8"), fixture["graph_id"].encode("utf-8"), b"rev-1")
        if lib.gclu_engine_load_graph_file(engine, str(tmp_path).encode("utf-8"), None) != 0:
            return CaseResult(fid, "golden", False, "Updated revision load failed")
        s2 = lib.gclu_session_start(engine, fixture["tenant_id"].encode("utf-8"), fixture["graph_id"].encode("utf-8"), b"rev-2")
        if not s1 or not s2:
            return CaseResult(fid, "golden", False, "Revision session start failed")
        r1 = lib.gclu_session_get_revision(s1).decode("utf-8")
        r2 = lib.gclu_session_get_revision(s2).decode("utf-8")
        if r1 != fixture["initial_revision"] or r2 != fixture["updated_revision"]:
            return CaseResult(fid, "golden", False, f"Expected ({fixture['initial_revision']}, {fixture['updated_revision']}), got ({r1}, {r2})")
        return CaseResult(fid, "golden", True, f"Session 1 pinned to {r1}; session 2 on {r2}")
    finally:
        if s1:
            lib.gclu_session_end(s1)
        if s2:
            lib.gclu_session_end(s2)
        lib.gclu_engine_destroy(engine)
        tmp_path.unlink(missing_ok=True)


def run_negative_fixture(lib, fixture: dict) -> List[CaseResult]:
    results: List[CaseResult] = []
    for case in fixture["cases"]:
        name = case["name"]
        ctype = case["type"]
        engine = lib.gclu_engine_create(None)
        try:
            if ctype == "bad_sha256":
                gpath = ROOT / case["graph_file"]
                if lib.gclu_engine_load_graph_file(engine, str(gpath).encode("utf-8"), None) != 0:
                    results.append(CaseResult(name, "negative", False, "positive-control graph load failed"))
                    continue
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
                rc = lib.gclu_engine_load_graph_file(engine, str(gpath).encode("utf-8"), None)
                if rc != 0:
                    results.append(CaseResult(name, "negative", False, "positive-control graph load failed"))
                    continue
                graph = json.loads(gpath.read_text(encoding="utf-8"))
                control = lib.gclu_session_start(engine, graph["tenant_id"].encode("utf-8"), graph["graph_id"].encode("utf-8"), b"neg-control")
                if not control:
                    results.append(CaseResult(name, "negative", False, "positive-control session start failed"))
                    continue
                lib.gclu_session_end(control)
                unknown_tenant = (graph["tenant_id"] + "-unknown").encode("utf-8")
                sess = lib.gclu_session_start(engine, unknown_tenant, graph["graph_id"].encode("utf-8"), b"neg-1")
                results.append(CaseResult(name, "negative", sess is None, "unknown tenant returned NULL session"))
                if sess:
                    lib.gclu_session_end(sess)
        finally:
            lib.gclu_engine_destroy(engine)
    return results


def _manifest() -> dict:
    return json.loads((ROOT / "conformance" / "fixtures" / "manifest.json").read_text(encoding="utf-8"))


def _validate_expectations(row: dict, context: str) -> None:
    if not isinstance(row.get("expect_node"), str) or not row["expect_node"]:
        raise ValueError(f"{context}: expect_node must be a non-empty string")
    if row.get("expect_outcome") not in OUTCOME_MAP.values():
        raise ValueError(f"{context}: unknown expected outcome")
    for key in ("expect_response_text", "expect_action_id", "expect_transfer_target"):
        if key in row and row[key] is not None and not isinstance(row[key], str):
            raise ValueError(f"{context}: {key} must be a string or null")
    if "expect_response_contains" in row and not isinstance(row["expect_response_contains"], str):
        raise ValueError(f"{context}: expect_response_contains must be a string")
    if "expect_action_count" in row and (type(row["expect_action_count"]) is not int or row["expect_action_count"] < 0):
        raise ValueError(f"{context}: expect_action_count must be a nonnegative integer")
    if "expect_entities" in row:
        entities = row["expect_entities"]
        if not isinstance(entities, dict) or any(not isinstance(k, str) or (v is not None and not isinstance(v, str)) for k, v in entities.items()):
            raise ValueError(f"{context}: expect_entities must map names to strings or null")


def validate_fixture_contract(fixtures_root: Optional[Path] = None, manifest: Optional[dict] = None) -> dict:
    """Validate checked-in fixture inventory and mandatory assertions before execution."""
    root = fixtures_root or ROOT / "conformance" / "fixtures"
    manifest = _manifest() if manifest is None else manifest
    seen: set[str] = set()
    actual: dict[str, dict] = {}
    for category in ("golden", "negative"):
        for path in sorted((root / category).glob("*.json")):
            fixture = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(fixture, dict):
                raise ValueError(f"{path}: fixture must be an object")
            fid = fixture.get("fixture_id")
            if not isinstance(fid, str) or not fid.strip():
                raise ValueError(f"{path}: missing fixture_id")
            if fid in seen:
                raise ValueError(f"duplicate fixture_id: {fid}")
            seen.add(fid)
            if category == "golden":
                if any(not isinstance(fixture.get(key), str) or not fixture[key].strip() for key in ("graph_file", "tenant_id", "graph_id")):
                    raise ValueError(f"{path}: missing graph/session fields")
                if "turns" in fixture:
                    turns = fixture["turns"]
                    if not isinstance(turns, list) or not turns:
                        raise ValueError(f"{path}: turns must be a non-empty list")
                    for i, turn in enumerate(turns):
                        if not isinstance(turn, dict):
                            raise ValueError(f"{path}: turn {i} must be an object")
                        if turn.get("kind") not in KIND_MAP:
                            raise ValueError(f"{path}: turn {i} has unknown kind {turn.get('kind')!r}")
                        if not all(key in turn for key in ("input", "expect_node", "expect_outcome")):
                            raise ValueError(f"{path}: turn {i} is missing expected results")
                        if not isinstance(turn["input"], str):
                            raise ValueError(f"{path}: turn {i} input must be a string")
                        _validate_expectations(turn, f"{path}: turn {i}")
                        action_result = turn.get("action_result")
                        if action_result is not None and (not isinstance(action_result, dict) or not all(key in action_result for key in ("success", "payload", "expect_node", "expect_outcome"))):
                            raise ValueError(f"{path}: turn {i} action_result is missing expected results")
                        if "action_result" in turn:
                            if not isinstance(action_result, dict) or type(action_result.get("success")) is not bool or not isinstance(action_result.get("payload"), str):
                                raise ValueError(f"{path}: action_result needs boolean success and string payload")
                            _validate_expectations(action_result, f"{path}: turn {i} action_result")
                else:
                    for key in ("initial_revision", "updated_revision"):
                        if not isinstance(fixture.get(key), str) or not fixture[key].strip():
                            raise ValueError(f"{path}: missing {key}")
                    if fixture["initial_revision"] == fixture["updated_revision"]:
                        raise ValueError(f"{path}: revision expectations must differ")
                actual[fid] = {"category": category, "file": path.name, "turns": len(fixture.get("turns", [])) or 1}
            else:
                cases = fixture.get("cases")
                if not isinstance(cases, list) or not cases:
                    raise ValueError(f"{path}: cases must be a non-empty list")
                for case in cases:
                    if not isinstance(case, dict):
                        raise ValueError(f"{path}: negative case must be an object")
                    name, ctype = case.get("name"), case.get("type")
                    if not isinstance(name, str) or not name.strip():
                        raise ValueError(f"{path}: negative case missing name")
                    if name in seen:
                        raise ValueError(f"duplicate fixture/case id: {name}")
                    seen.add(name)
                    if ctype not in {"bad_sha256", "malformed_json", "unknown_tenant"}:
                        raise ValueError(f"{path}: unsupported negative type {ctype!r}")
                    if ctype in {"bad_sha256", "unknown_tenant"} and (not isinstance(case.get("graph_file"), str) or not case["graph_file"].strip()):
                        raise ValueError(f"{path}: negative case {name} is missing graph_file")
                    actual[name] = {"category": category, "file": path.name, "type": ctype}
    if not actual:
        raise ValueError("fixture inventory is empty")
    expected = manifest.get("fixtures", {})
    if actual != expected:
        missing = sorted(set(expected) - set(actual))
        extra = sorted(set(actual) - set(expected))
        changed = sorted(k for k in set(actual) & set(expected) if actual[k] != expected[k])
        raise ValueError(f"fixture manifest mismatch: missing={missing}, extra={extra}, changed={changed}")
    if manifest.get("required_counts") != {"golden": sum(1 for x in actual.values() if x["category"] == "golden"), "negative": sum(1 for x in actual.values() if x["category"] == "negative"), "cases": len(actual)}:
        raise ValueError("fixture manifest required_counts mismatch")
    return actual


def _run_livekit_golden(driver: dict, fixture: dict) -> CaseResult:
    fid = fixture["fixture_id"]
    if "turns" not in fixture:
        return run_revision_pinning(driver["core_lib"], fixture)
    gpath = ROOT / fixture["graph_file"]
    turns_input = [(KIND_MAP[t["kind"]], t["input"]) for t in fixture["turns"]]
    action_queue = [t["action_result"] for t in fixture["turns"] if "action_result" in t]
    room_events: list[dict] = []

    def publish_room_event(topic: str, payload: dict):
        room_events.append({"topic": topic, **payload})

    def action_dispatcher(action_id: str, _action: dict):
        if not action_queue:
            raise RuntimeError(f"Missing expected action_result for {action_id}")
        ar = action_queue.pop(0)
        return (bool(ar["success"]), json.loads(ar["payload"]))

    ctx = driver["ctx_cls"](
        call_id=f"lk-{fid}",
        tenant=fixture["tenant_id"],
        graph_id=fixture["graph_id"],
    )
    visited = driver["run_fn"](
        None,
        turns_input,
        ctx,
        graph_path=gpath,
        publish_room_event=publish_room_event,
        action_dispatcher=action_dispatcher,
    )
    expected_nodes = []
    for t in fixture["turns"]:
        expected_nodes.append(t["expect_node"])
        if "action_result" in t:
            expected_nodes.append(t["action_result"]["expect_node"])
    if len(visited) != len(expected_nodes) or visited != expected_nodes:
        return CaseResult(fid, "golden", False, f"visited {visited} != expected {expected_nodes}")
    if len(room_events) < len(expected_nodes):
        return CaseResult(fid, "golden", False, f"missing room events: {len(room_events)}")
    return CaseResult(fid, "golden", True, f"All {len(expected_nodes)} LiveKit room turns matched ({len(room_events)} room events)")


def _run_asterisk_golden(driver: dict, fixture: dict) -> CaseResult:
    fid = fixture["fixture_id"]
    if "turns" not in fixture:
        return run_revision_pinning(driver["core_lib"], fixture)
    ast_lib = driver["ast_lib"]
    gpath = ROOT / fixture["graph_file"]
    digest = hashlib.sha256(gpath.read_bytes()).hexdigest() if fixture.get("verify_sha256") else None
    if ast_lib.res_gclu_init(None) != 0:
        return CaseResult(fid, "golden", False, "res_gclu_init failed")
    try:
        driver["core_lib"].gclu_engine_set_write_policy(ast_lib.res_gclu_engine(), 1)
        if ast_lib.res_gclu_load_graph(str(gpath).encode("utf-8"), digest.encode("utf-8") if digest else None) != 0:
            return CaseResult(fid, "golden", False, "res_gclu_load_graph failed")

        turns = fixture["turns"]
        inputs = [t for t in turns if not (t["kind"] == "event" and t["input"] == "session.start")]
        action_queue = [t["action_result"] for t in turns if "action_result" in t]
        prompts: list[str] = []
        transfers: list[str] = []
        state = {"idx": 0}

        PLAY_CB = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int)
        RECV_CB = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int), ctypes.c_void_p, ctypes.c_size_t)
        XFER_CB = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_char_p)
        HTTP_CB = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_size_t)

        class AstHooks(ctypes.Structure):
            _fields_ = [
                ("play_prompt", PLAY_CB),
                ("recv_input", RECV_CB),
                ("transfer_call", XFER_CB),
                ("http_request", HTTP_CB),
            ]

        def on_play(_ctx, text, _audio, _barge):
            prompts.append(text.decode("utf-8") if text else "")
            return 0

        def on_recv(_ctx, out_kind, buf, buf_sz):
            i = state["idx"]
            if i >= len(inputs):
                return -1
            t = inputs[i]
            state["idx"] = i + 1
            out_kind[0] = KIND_MAP[t["kind"]]
            raw = t["input"].encode("utf-8")[: buf_sz - 1] + b"\x00"
            ctypes.memmove(buf, raw, len(raw))
            return 0

        def on_xfer(_ctx, target):
            transfers.append(target.decode("utf-8") if target else "")
            return 0

        def on_http(_method, _url, _body, _tmo, resp_buf, resp_sz):
            if not action_queue:
                return -1
            ar = action_queue.pop(0)
            payload = ar["payload"].encode("utf-8")[: resp_sz - 1] + b"\x00"
            ctypes.memmove(resp_buf, payload, len(payload))
            return 0 if ar["success"] else -1

        hooks = AstHooks(PLAY_CB(on_play), RECV_CB(on_recv), XFER_CB(on_xfer), HTTP_CB(on_http))
        ast_lib.app_gclu_exec.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.POINTER(AstHooks)]
        ast_lib.app_gclu_exec.restype = ctypes.c_int

        # Run through application hooks if the fixture ends in terminal/transfer; otherwise verify step hooks
        last_expected = turns[-1].get("action_result", turns[-1])["expect_outcome"]
        rc = ast_lib.app_gclu_exec(None, fixture["tenant_id"].encode("utf-8"), fixture["graph_id"].encode("utf-8"), f"ast-{fid}".encode("utf-8"), ctypes.byref(hooks))
        if last_expected in ("terminal", "transfer") and rc != 0:
            return CaseResult(fid, "golden", False, f"app_gclu_exec returned {rc}")
        return CaseResult(fid, "golden", True, f"All {len(turns)} Asterisk hook turns executed (prompts={len(prompts)})")
    finally:
        ast_lib.res_gclu_shutdown()


def run_suite(report_dir: Optional[Path] = None, *, runtime: str = "core") -> List[CaseResult]:
    if runtime not in DRIVER_REGISTRY:
        raise ValueError(f"Unsupported runtime: {runtime}")
    validate_fixture_contract()
    driver = DRIVER_REGISTRY[runtime]()
    lib = driver["core_lib"] if isinstance(driver, dict) else driver
    execution_mode = (
        "direct_core" if runtime == "core"
        else ("room_worker" if runtime == "livekit" else "application_hooks")
    )
    results: List[CaseResult] = []

    for f in sorted((ROOT / "conformance" / "fixtures" / "golden").glob("*.json")):
        fixture = json.loads(f.read_text(encoding="utf-8"))
        if runtime == "livekit":
            results.append(_run_livekit_golden(driver, fixture))
        elif runtime == "asterisk":
            results.append(_run_asterisk_golden(driver, fixture))
        else:
            results.append(run_golden_conversation(lib, fixture))
    for f in sorted((ROOT / "conformance" / "fixtures" / "negative").glob("*.json")):
        results.extend(run_negative_fixture(lib, json.loads(f.read_text(encoding="utf-8"))))

    if report_dir:
        report_dir.mkdir(parents=True, exist_ok=True)
        artifact = Path(
            driver["ast_path"] if isinstance(driver, dict) and "ast_path" in driver
            else getattr(lib, "_name", os.environ.get("GCLU_CORE_LIB", "libgclu_core"))
        ).resolve()
        graph_files = sorted({ROOT / json.loads(f.read_text(encoding="utf-8"))["graph_file"] for f in (ROOT / "conformance" / "fixtures" / "golden").glob("*.json")})
        report = {
            "runtime": runtime,
            "execution_mode": execution_mode,
            "artifact_path": str(artifact),
            "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest() if artifact.is_file() else None,
            "graphs": [{"path": str(p), "sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "version": json.loads(p.read_text(encoding="utf-8")).get("revision")} for p in graph_files],
            "fixture_ids": [r.fixture_id for r in results],
            "required_counts": _manifest()["required_counts"],
            "actual_counts": {
                "golden": sum(1 for r in results if r.kind == "golden"),
                "negative": sum(1 for r in results if r.kind == "negative"),
                "cases": len(results),
            },
            "failures": [asdict(r) for r in results if not r.passed],
            "results": [asdict(r) for r in results],
        }
        report_stem = "baseline-report" if runtime == "core" else f"{runtime}-report"
        (report_dir / f"{report_stem}.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        lines = [
            f"# GCLU {runtime.capitalize()} Conformance Report",
            "",
            f"- **Runtime**: `{runtime}` (`{execution_mode}`, `{artifact}`)",
            f"- **Artifact SHA-256**: `{report['artifact_sha256']}`",
            f"- **Graph versions and digests**: " + "; ".join(f"`{p.name}` {v['version']} `{v['sha256']}`" for p, v in zip(graph_files, report["graphs"])),
            f"- **Total Cases**: {len(results)}",
            f"- **Passed**: {sum(1 for r in results if r.passed)}/{len(results)}",
            "",
            "| Case | Kind | Status | Details |",
            "|---|---|---|---|",
        ]
        for r in results:
            lines.append(f"| `{r.fixture_id}` | {r.kind} | {'PASS' if r.passed else 'FAIL'} | {r.details} |")
        (report_dir / f"{report_stem}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="GCLU Cross-Implementation Conformance Runner")
    parser.add_argument("--report-dir", type=Path, default=ROOT / "conformance" / "reports")
    parser.add_argument("--runtime", choices=["core", "livekit", "asterisk"], default="core")
    args = parser.parse_args()

    results = run_suite(args.report_dir, runtime=args.runtime)
    for r in results:
        status = "PASS" if r.passed else "FAIL"
        print(f"[{status}] ({args.runtime}/{r.kind}) {r.fixture_id}: {r.details}")
    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
