#!/usr/bin/env python3
"""Check the v1 GCLU Core C ABI against its headers and shared library."""
from __future__ import annotations

import ctypes
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "modules/core/tests/exports-v1.txt"
PROBE = ROOT / "modules/core/tests/abi_probe.c"


sys.path.insert(0, str(ROOT / "compiler" / "src"))
from gclu_runtime import RuntimeConfig, TurnResult


class CallAttrs(ctypes.Structure):
    _fields_ = [("did", ctypes.c_char_p), ("ani", ctypes.c_char_p), ("tenant", ctypes.c_char_p),
                ("graph_id", ctypes.c_char_p), ("call_id", ctypes.c_char_p),
                ("header_keys", ctypes.POINTER(ctypes.c_char_p)),
                ("header_vals", ctypes.POINTER(ctypes.c_char_p)), ("header_count", ctypes.c_size_t)]


DBLookup = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(CallAttrs),
                            ctypes.POINTER(ctypes.c_char), ctypes.c_size_t,
                            ctypes.POINTER(ctypes.c_int))


class ResolverConfig(ctypes.Structure):
    _fields_ = [("source_kind", ctypes.c_int), ("config_file_path", ctypes.c_char_p),
                ("url_template", ctypes.c_char_p), ("http_timeout_ms", ctypes.c_int),
                ("db_ctx", ctypes.c_void_p), ("db_lookup", DBLookup)]


def failure(message: str) -> None:
    raise RuntimeError(message)


def check_exports(path: Path, expected: list[str]) -> ctypes.CDLL:
    try:
        library = ctypes.CDLL(str(path))
    except OSError as exc:
        failure(f"ABI: cannot load GCLU_CORE_LIB '{path}': {exc}")
    for name in expected:
        try:
            getattr(library, name)
        except AttributeError:
            failure(f"ABI: missing required exported symbol: {name}")
    return library


def layout_values() -> dict[str, tuple[int, int, int]]:
    structures = {"gclu_runtime_config_t": RuntimeConfig, "gclu_turn_result_t": TurnResult,
                  "gclu_call_attrs_t": CallAttrs, "gclu_resolver_config_t": ResolverConfig}
    values: dict[str, tuple[int, int, int]] = {}
    for name, typ in structures.items():
        values[f"size {name}"] = (ctypes.sizeof(typ), ctypes.alignment(typ), 0)
        for field, _ in typ._fields_:
            values[f"field {field}"] = (getattr(typ, field).offset, 0, 0)
    return values


def check_layout(cc: str) -> None:
    with tempfile.TemporaryDirectory(prefix="gclu-abi-", dir="/tmp") as tmp:
        exe = Path(tmp) / "abi_probe"
        command = [cc, "-std=c11", "-I", str(ROOT / "modules/core/include"), str(PROBE), "-o", str(exe)]
        result = subprocess.run(command, text=True, capture_output=True)
        if result.returncode:
            failure("ABI: failed to compile C probe:\n" + result.stderr.strip())
        result = subprocess.run([str(exe)], text=True, capture_output=True)
        if result.returncode:
            failure("ABI: C probe failed:\n" + result.stderr.strip())
        actual: dict[str, tuple[int, int, int]] = {}
        enum_expected = {"enum input": (0, 1, 2), "enum outcome": (0, 1, 2, 3, -1),
                         "enum source": (0, 1, 2)}
        for line in result.stdout.splitlines():
            bits = line.split()
            if bits[0] == "size":
                actual[f"size {bits[1]}"] = (int(bits[2]), int(bits[3]), 0)
            elif bits[0] == "field":
                actual[f"field {bits[1]}"] = (int(bits[2]), 0, 0)
            elif bits[0] == "enum":
                values = tuple(map(int, bits[2:]))
                want = enum_expected[f"enum {bits[1]}"]
                if values != want:
                    failure(f"ABI: enum {bits[1]} values differ: C={values}, ctypes/header contract={want}")
        for key, want in layout_values().items():
            got = actual.get(key)
            if got != want:
                failure(f"ABI: {key} differs: C={got}, ctypes={want}")


def main() -> int:
    library = os.environ.get("GCLU_CORE_LIB")
    if not library:
        print("ABI: set GCLU_CORE_LIB to the shared library to check", file=sys.stderr)
        return 2
    try:
        expected = [line.strip() for line in MANIFEST.read_text(encoding="utf-8").splitlines()
                    if line.strip() and not line.lstrip().startswith("#")]
        if not expected:
            failure("ABI: empty export manifest")
        core = check_exports(Path(library), expected)
        check_layout(os.environ.get("CC", "cc"))
        core.gclu_engine_create.argtypes = [ctypes.POINTER(RuntimeConfig)]
        core.gclu_engine_create.restype = ctypes.c_void_p
        core.gclu_engine_destroy.argtypes = [ctypes.c_void_p]
        core.gclu_engine_destroy.restype = None
        engine = core.gclu_engine_create(ctypes.byref(RuntimeConfig()))
        if not engine:
            failure("ABI: C calling convention smoke test failed")
        core.gclu_engine_destroy(engine)
        # Compile an empty shared-library test double and pin the missing-export error text.
        with tempfile.TemporaryDirectory(prefix="gclu-abi-double-", dir="/tmp") as tmp:
            source, double = Path(tmp) / "empty.c", Path(tmp) / "empty.so"
            source.write_text("int gclu_test_double_present(void) { return 0; }\n", encoding="utf-8")
            result = subprocess.run([os.environ.get("CC", "cc"), "-shared", "-fPIC", str(source), "-o", str(double)],
                                    text=True, capture_output=True)
            if result.returncode:
                failure("ABI: failed to compile omitted-symbol test double:\n" + result.stderr.strip())
            try:
                check_exports(double, expected)
            except RuntimeError as exc:
                expected_diagnostic = f"ABI: missing required exported symbol: {expected[0]}"
                if str(exc) != expected_diagnostic:
                    raise
            else:
                failure("ABI: omitted-symbol test double unexpectedly passed")
    except (RuntimeError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"ABI: checked {len(expected)} exports and C/ctypes layouts for {library}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
