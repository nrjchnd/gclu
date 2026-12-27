"""Shared ctypes bindings for the GCLU core runtime."""
from __future__ import annotations

import ctypes
import os
import sys
from pathlib import Path
from typing import Optional, Union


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


def _bind(lib: ctypes.CDLL) -> ctypes.CDLL:
    lib.gclu_engine_create.argtypes = [ctypes.POINTER(RuntimeConfig)]
    lib.gclu_engine_create.restype = ctypes.c_void_p
    lib.gclu_engine_load_graph_file.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.gclu_engine_load_graph_file.restype = ctypes.c_int
    lib.gclu_engine_load_graph_memory.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]
    lib.gclu_engine_load_graph_memory.restype = ctypes.c_int
    lib.gclu_engine_activate_revision.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.gclu_engine_activate_revision.restype = ctypes.c_int
    lib.gclu_engine_destroy.argtypes = [ctypes.c_void_p]
    lib.gclu_engine_destroy.restype = None
    lib.gclu_session_start.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p, ctypes.c_char_p]
    lib.gclu_session_start.restype = ctypes.c_void_p
    lib.gclu_session_step.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p, ctypes.POINTER(TurnResult)]
    lib.gclu_session_step.restype = ctypes.c_int
    lib.gclu_session_action_result.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_char_p, ctypes.POINTER(TurnResult)]
    lib.gclu_session_action_result.restype = ctypes.c_int
    lib.gclu_session_end.argtypes = [ctypes.c_void_p]
    lib.gclu_session_end.restype = None
    lib.gclu_session_get_revision.argtypes = [ctypes.c_void_p]
    lib.gclu_session_get_revision.restype = ctypes.c_char_p
    lib.gclu_session_get_entity.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lib.gclu_session_get_entity.restype = ctypes.c_char_p
    return lib


def load_core_lib(path: Optional[Union[str, Path]] = None) -> ctypes.CDLL:
    """Load and bind libgclu_core, honoring explicit paths before build defaults."""
    configured = os.environ.get("GCLU_CORE_LIB")
    if path is None and configured:
        path = configured
    root = Path(__file__).resolve().parents[3]
    if path is not None:
        candidate = Path(path).expanduser()
        if not candidate.is_file():
            source = "GCLU_CORE_LIB" if configured and str(path) == configured else "library path"
            raise FileNotFoundError(f"{source} does not identify a file: {candidate}")
        return _bind(ctypes.CDLL(str(candidate.resolve())))

    if sys.platform == "win32":
        names = ("gclu_core.dll",)
    elif sys.platform == "darwin":
        names = ("libgclu_core.dylib",)
    else:
        names = ("libgclu_core.so",)
    build = root / "modules" / "core" / "build"
    for name in names:
        candidate = build / name
        if candidate.is_file():
            return _bind(ctypes.CDLL(str(candidate.resolve())))
    raise FileNotFoundError(f"libgclu_core not found in {build}; set GCLU_CORE_LIB to its path")


__all__ = ["RuntimeConfig", "TurnResult", "load_core_lib"]
