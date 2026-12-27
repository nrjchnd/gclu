from __future__ import annotations

import ctypes
from pathlib import Path

import pytest

from gclu_runtime import load_core_lib


class _Library:
    """Small stand-in that records the bindings installed by _bind."""

    def __getattr__(self, name: str):
        symbol = lambda *_args: None
        symbol.__name__ = name
        return symbol


def test_explicit_path_overrides_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    explicit = tmp_path / "explicit.so"
    configured = tmp_path / "configured.so"
    explicit.touch()
    configured.touch()
    library = _Library()
    loaded: list[str] = []

    def fake_cdll(path: str) -> _Library:
        loaded.append(path)
        return library

    monkeypatch.setenv("GCLU_CORE_LIB", str(configured))
    monkeypatch.setattr(ctypes, "CDLL", fake_cdll)

    assert load_core_lib(explicit) is library
    assert loaded == [str(explicit.resolve())]


def test_environment_path_is_used_when_no_explicit_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    configured = tmp_path / "configured.so"
    configured.touch()
    library = _Library()
    loaded: list[str] = []

    def fake_cdll(path: str) -> _Library:
        loaded.append(path)
        return library

    monkeypatch.setenv("GCLU_CORE_LIB", str(configured))
    monkeypatch.setattr(ctypes, "CDLL", fake_cdll)

    assert load_core_lib() is library
    assert loaded == [str(configured.resolve())]


@pytest.mark.parametrize("source", ["explicit", "environment"])
def test_missing_override_does_not_fall_through(
    source: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    missing = tmp_path / "missing-core-library.so"
    existing_fallback = tmp_path / "fallback.so"
    existing_fallback.touch()
    loaded: list[str] = []

    def fake_cdll(path: str) -> _Library:
        loaded.append(path)
        return _Library()

    monkeypatch.setattr(ctypes, "CDLL", fake_cdll)
    if source == "explicit":
        monkeypatch.setenv("GCLU_CORE_LIB", str(existing_fallback))
        call = lambda: load_core_lib(missing)
    else:
        monkeypatch.setenv("GCLU_CORE_LIB", str(missing))
        call = load_core_lib

    with pytest.raises(FileNotFoundError, match="does not identify a file"):
        call()
    assert loaded == []


def test_missing_symbol_diagnostic_names_the_symbol(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    candidate = tmp_path / "core.so"
    candidate.touch()
    monkeypatch.delenv("GCLU_CORE_LIB", raising=False)
    class MissingFirstSymbol:
        def __getattr__(self, name: str):
            raise AttributeError(f"undefined symbol: {name}")

    monkeypatch.setattr(ctypes, "CDLL", lambda _path: MissingFirstSymbol())

    with pytest.raises(AttributeError, match="gclu_engine_create"):
        load_core_lib(candidate)
