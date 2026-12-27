from __future__ import annotations

import json
import ctypes
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(ROOT / "modules" / "common"))

from gclu_config_resolver import CallContext
from livekit_gclu_worker import run_livekit_room_turns
import livekit_gclu_worker as worker
from gclu_runtime import TurnResult


def test_livekit_worker_restaurant_booking_with_config_and_room_bus(tmp_path: Path) -> None:
    lib = None  # Use the shared loader and the exact build selected by GCLU_CORE_LIB.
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
        action_dispatcher=lambda action_id, scope: (True, {
            "status": "confirmed",
            "action_id": action_id,
            "party_size": scope["entities"].get("party_size"),
        }),
    )
    assert visited == ["n_greet", "n_collect_party_size", "n_collect_time", "n_confirm_booking", "n_exec_book", "n_done"]
    assert len(room_events) == 6
    assert room_events[-1][0] == "gclu.events"


@pytest.mark.parametrize("dispatcher", [None, lambda _action_id, _scope: (_ for _ in ()).throw(RuntimeError("backend unavailable"))])
def test_livekit_worker_failed_action_does_not_reach_success_node(tmp_path: Path, dispatcher) -> None:
    gpath = ROOT / "modules" / "examples" / "restaurant-booking.gclu.json"
    cfg = tmp_path / "lk_routes.json"
    cfg.write_text(json.dumps({"routes": {"demo-bistro": str(gpath)}}), encoding="utf-8")
    kwargs = {} if dispatcher is None else {"action_dispatcher": dispatcher}

    visited = run_livekit_room_turns(
        None,
        [(2, "session.start"), (0, "book a table"), (0, "eight"), (0, "eight"), (1, "1")],
        ctx=CallContext(tenant="demo-bistro", call_id="lk-room-action-fail"),
        config_file=cfg,
        **kwargs,
    )

    assert "n_done" not in visited
    assert visited[-1] == "n_escalate"


class _Function:
    def __init__(self, fn):
        self.fn = fn

    def __call__(self, *args):
        return self.fn(*args)


class _FakeLib:
    def __init__(self, *, load_status: int = 0, step_status: int = 0, action_id: bytes | None = None):
        self.cleaned: list[str] = []
        self.action_results: list[tuple[int, bytes]] = []
        self.action_id = action_id
        self.gclu_engine_create = _Function(lambda _cfg: 101)
        self.gclu_engine_load_graph_memory = _Function(lambda *_args: load_status)
        self.gclu_engine_destroy = _Function(lambda _eng: self.cleaned.append("engine"))
        self.gclu_session_start = _Function(lambda *_args: 202)
        self.gclu_session_end = _Function(lambda _sess: self.cleaned.append("session"))

        def step(_sess, _kind, _text, out):
            if step_status == 0:
                result = ctypes.cast(out, ctypes.POINTER(TurnResult)).contents
                result.current_node_id = b"n_test"
                result.action_id = self.action_id
                result.outcome = 1 if self.action_id else 0
            return step_status

        self.gclu_session_step = _Function(step)
        def action_result(_sess, success, payload, out):
            self.action_results.append((success, payload))
            ctypes.cast(out, ctypes.POINTER(TurnResult)).contents.current_node_id = b"n_after_action"
            return 0

        self.gclu_session_action_result = _Function(action_result)
        self.gclu_session_get_entity = _Function(lambda _sess, _name: None)


def _minimal_config(tmp_path: Path) -> Path:
    cfg = tmp_path / "routes.json"
    graph = tmp_path / "graph.json"
    graph.write_text(json.dumps({"tenant_id": "t", "graph_id": "g", "actions": {"act_test": {"type": "test"}}}), encoding="utf-8")
    cfg.write_text(json.dumps({"routes": {"t": str(graph)}}), encoding="utf-8")
    return cfg


def test_worker_checks_failures_and_cleans_up_engine(monkeypatch, tmp_path: Path) -> None:
    fake = _FakeLib(load_status=7)
    monkeypatch.setattr(worker, "load_core_lib", lambda _path: fake)
    try:
        run_livekit_room_turns(Path("unused"), [], CallContext(tenant="t", call_id="c"), config_file=_minimal_config(tmp_path))
    except RuntimeError as exc:
        assert "status 7" in str(exc)
    else:
        raise AssertionError("graph load failure should be surfaced")
    assert fake.cleaned == ["engine"]


def test_worker_checks_step_failure_and_cleans_up_session_and_engine(monkeypatch, tmp_path: Path) -> None:
    fake = _FakeLib(step_status=9)
    monkeypatch.setattr(worker, "load_core_lib", lambda _path: fake)
    try:
        run_livekit_room_turns(Path("unused"), [(0, "hello")], CallContext(tenant="t", call_id="c"), config_file=_minimal_config(tmp_path))
    except RuntimeError as exc:
        assert "status 9" in str(exc)
    else:
        raise AssertionError("step failure should be surfaced")
    assert fake.cleaned == ["session", "engine"]


def test_action_without_dispatcher_is_reported_as_failure(monkeypatch, tmp_path: Path) -> None:
    fake = _FakeLib(action_id=b"act_test")
    monkeypatch.setattr(worker, "load_core_lib", lambda _path: fake)
    run_livekit_room_turns(Path("unused"), [(0, "hello")], CallContext(tenant="t", call_id="c"), config_file=_minimal_config(tmp_path))
    assert fake.action_results[0][0] == 0
    assert fake.action_results[0] == (0, b'{"error":"action_dispatch_failed"}')
    assert fake.cleaned == ["session", "engine"]


def test_action_dispatcher_result_is_forwarded(monkeypatch, tmp_path: Path) -> None:
    fake = _FakeLib(action_id=b"act_test")
    monkeypatch.setattr(worker, "load_core_lib", lambda _path: fake)
    seen: list[tuple[str, dict]] = []

    def dispatch(action_id: str, scope: dict) -> tuple[bool, dict]:
        seen.append((action_id, scope))
        return True, {"booking_id": "test-42"}

    run_livekit_room_turns(Path("unused"), [(0, "hello")], CallContext(tenant="t", call_id="c"), config_file=_minimal_config(tmp_path), action_dispatcher=dispatch)
    assert seen == [("act_test", {"action": {"type": "test"}, "entities": {}})]
    assert fake.action_results == [(1, b'{"booking_id":"test-42"}')]


def test_action_dispatcher_failure_result_is_failed(monkeypatch, tmp_path: Path) -> None:
    fake = _FakeLib(action_id=b"act_test")
    monkeypatch.setattr(worker, "load_core_lib", lambda _path: fake)
    run_livekit_room_turns(
        Path("unused"), [(0, "hello")], CallContext(tenant="t", call_id="c"),
        config_file=_minimal_config(tmp_path), action_dispatcher=lambda _id, _scope: (False, {"detail": "private"}),
    )
    assert fake.action_results == [(0, b'{"error":"action_failed"}')]


def test_unserializable_dispatcher_result_is_failed(monkeypatch, tmp_path: Path) -> None:
    fake = _FakeLib(action_id=b"act_test")
    monkeypatch.setattr(worker, "load_core_lib", lambda _path: fake)
    run_livekit_room_turns(
        Path("unused"), [(0, "hello")], CallContext(tenant="t", call_id="c"),
        config_file=_minimal_config(tmp_path), action_dispatcher=lambda _id, _scope: (True, {"bad": float("nan")}),
    )
    assert fake.action_results == [(0, b'{"error":"action_dispatch_failed"}')]


def test_action_dispatcher_exception_is_failed_and_cleaned_up(monkeypatch, tmp_path: Path) -> None:
    fake = _FakeLib(action_id=b"act_test")
    monkeypatch.setattr(worker, "load_core_lib", lambda _path: fake)

    def fail(_action_id, _scope):
        raise ValueError("backend unavailable")

    run_livekit_room_turns(Path("unused"), [(0, "hello")], CallContext(tenant="t", call_id="c"), config_file=_minimal_config(tmp_path), action_dispatcher=fail)
    assert fake.action_results[0][0] == 0
    assert fake.action_results[0] == (0, b'{"error":"action_dispatch_failed"}')
    assert fake.cleaned == ["session", "engine"]
