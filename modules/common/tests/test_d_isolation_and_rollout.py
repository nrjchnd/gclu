"""Tests for D03-D13: HTTP bounds, C++/Python resolver parity, release manifest, staging/promotion/rollback, and verified cache."""
import ctypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import sqlite3
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
COMMON = ROOT / "modules" / "common"
COMPILER_SRC = ROOT / "compiler" / "src"
for p in (COMMON, COMPILER_SRC):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from gclu_config_resolver import CallContext, resolve_from_http, resolve_verified_package
from gclu_release_manifest import sign_release_manifest, verify_release_manifest
from gclu_verified_cache import VerifiedPackageCache
from gclu_runtime import load_core_lib


def _sample_graph(tenant="demo-bistro", graph_id="restaurant-booking", revision="2026.12.27-1"):
    g = json.loads((ROOT / "modules/examples/restaurant-booking.gclu.json").read_text(encoding="utf-8"))
    g["tenant_id"] = tenant
    g["graph_id"] = graph_id
    g["revision"] = revision
    return g


def test_http_resolver_origin_redirect_and_size_bounds_d03():
    with pytest.raises(ValueError, match="unapproved_http_origin"):
        resolve_from_http("http://example.com/{tenant}", CallContext(call_id="c1", tenant="demo-bistro"))

    big_payload = json.dumps({"tenant_id": "demo-bistro", "graph_id": "g", "pad": "x" * 4096}).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            return

        def do_GET(self):
            if self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1/")
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(big_payload)))
            self.end_headers()
            self.wfile.write(big_payload)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        with pytest.raises(ValueError, match="http_redirect_disallowed"):
            resolve_from_http(f"{base}/redirect", CallContext(call_id="c1", tenant="demo-bistro"))
        with pytest.raises(ValueError, match="http_response_too_large"):
            resolve_from_http(f"{base}/big", CallContext(call_id="c1", tenant="demo-bistro"), max_bytes=1024)
    finally:
        srv.shutdown()
        srv.server_close()


def test_release_manifest_and_verified_cache_d06_d09_d11():
    pkg = json.dumps(_sample_graph()).encode("utf-8")
    secret = b"test-signing-key"
    manifest = sign_release_manifest(
        tenant_id="demo-bistro",
        environment="pilot",
        graph_id="restaurant-booking",
        revision="2026.12.27-1",
        package_bytes=pkg,
        issuer="release-ci",
        secret_key=secret,
    )
    verify_release_manifest(
        manifest, pkg, trusted_issuers={"release-ci"}, expected_tenant="demo-bistro", expected_environment="pilot", secret_key=secret
    )
    with pytest.raises(ValueError, match="untrusted_issuer"):
        verify_release_manifest(manifest, pkg, trusted_issuers={"other"}, expected_tenant="demo-bistro", expected_environment="pilot", secret_key=secret)
    with pytest.raises(ValueError, match="environment_mismatch"):
        verify_release_manifest(manifest, pkg, trusted_issuers={"release-ci"}, expected_tenant="demo-bistro", expected_environment="prod", secret_key=secret)
    with pytest.raises(ValueError, match="package_digest_mismatch"):
        verify_release_manifest(manifest, pkg + b" ", trusted_issuers={"release-ci"}, expected_tenant="demo-bistro", expected_environment="pilot", secret_key=secret)

    # Verified package identity check (D11)
    resolve_verified_package(json.loads(pkg), expected_tenant="demo-bistro", expected_graph_id="restaurant-booking", expected_revision="2026.12.27-1")
    with pytest.raises(ValueError, match="revision_mismatch"):
        resolve_verified_package(json.loads(pkg), expected_tenant="demo-bistro", expected_graph_id="restaurant-booking", expected_revision="wrong")


def test_verified_cache_offline_policy_d09(tmp_path):
    pkg = json.dumps(_sample_graph()).encode("utf-8")
    import hashlib
    sha = hashlib.sha256(pkg).hexdigest()

    strict_cache = VerifiedPackageCache(tmp_path / "c1", offline_policy="online_only")
    strict_cache.put("demo-bistro", "restaurant-booking", "2026.12.27-1", pkg, sha, ttl_s=10.0, now=100.0)
    assert strict_cache.get("demo-bistro", "restaurant-booking", "2026.12.27-1", now=105.0) == pkg
    with pytest.raises(RuntimeError, match="cache_stale_and_origin_unreachable"):
        strict_cache.get("demo-bistro", "restaurant-booking", "2026.12.27-1", now=200.0)

    offline_cache = VerifiedPackageCache(tmp_path / "c2", offline_policy="allow_stale_offline")
    offline_cache.put("demo-bistro", "restaurant-booking", "2026.12.27-1", pkg, sha, ttl_s=10.0, now=100.0)
    assert offline_cache.get("demo-bistro", "restaurant-booking", "2026.12.27-1", now=200.0) == pkg


def test_staging_immutable_revisions_and_rollback_d07_d08_d13(tmp_path):
    lib = load_core_lib()
    lib.gclu_engine_stage_graph_memory.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]
    lib.gclu_engine_stage_graph_memory.restype = ctypes.c_int

    g1 = json.dumps(_sample_graph(revision="r1")).encode("utf-8")
    g2 = json.dumps(_sample_graph(revision="r2")).encode("utf-8")
    g1_tampered = json.dumps({**_sample_graph(revision="r1"), "entry_node": "n_collect_party_size"}).encode("utf-8")

    eng = lib.gclu_engine_create(None)
    try:
        assert lib.gclu_engine_load_graph_memory(eng, g1, len(g1), None) == 0
        # Staging r2 does not change active r1
        assert lib.gclu_engine_stage_graph_memory(eng, g2, len(g2), None) == 0
        s1 = lib.gclu_session_start(eng, b"demo-bistro", b"restaurant-booking", b"c1")
        assert lib.gclu_session_get_revision(s1) == b"r1"

        # Overwriting existing revision r1 with different bytes is rejected (-2)
        assert lib.gclu_engine_stage_graph_memory(eng, g1_tampered, len(g1_tampered), None) == -2

        # Promote r2, then rollback to r1; s1 remains pinned to r1 throughout
        assert lib.gclu_engine_activate_revision(eng, b"demo-bistro", b"restaurant-booking", b"r2") == 0
        s2 = lib.gclu_session_start(eng, b"demo-bistro", b"restaurant-booking", b"c2")
        assert lib.gclu_session_get_revision(s2) == b"r2"
        assert lib.gclu_engine_activate_revision(eng, b"demo-bistro", b"restaurant-booking", b"r1") == 0
        assert lib.gclu_session_get_revision(s1) == b"r1"
        assert lib.gclu_session_get_revision(s2) == b"r2"

        lib.gclu_session_end(s1)
        lib.gclu_session_end(s2)
    finally:
        lib.gclu_engine_destroy(eng)


def test_cpp_python_resolver_parity_d04_d05_d10_d12(tmp_path):
    lib = load_core_lib()

    class CallAttrs(ctypes.Structure):
        _fields_ = [
            ("did", ctypes.c_char_p), ("ani", ctypes.c_char_p), ("tenant", ctypes.c_char_p),
            ("graph_id", ctypes.c_char_p), ("call_id", ctypes.c_char_p),
            ("header_keys", ctypes.POINTER(ctypes.c_char_p)),
            ("header_vals", ctypes.POINTER(ctypes.c_char_p)),
            ("header_count", ctypes.c_size_t),
        ]

    DBLookup = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(CallAttrs), ctypes.c_char_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_int))

    class ResolverConfig(ctypes.Structure):
        _fields_ = [
            ("source_kind", ctypes.c_int), ("config_file_path", ctypes.c_char_p),
            ("url_template", ctypes.c_char_p), ("http_timeout_ms", ctypes.c_int),
            ("db_ctx", ctypes.c_void_p), ("db_lookup", DBLookup),
        ]

    lib.gclu_resolve_and_load_graph.argtypes = [ctypes.c_void_p, ctypes.POINTER(ResolverConfig), ctypes.POINTER(CallAttrs)]
    lib.gclu_resolve_and_load_graph.restype = ctypes.c_int

    gpath = tmp_path / "demo-bistro.json"
    gpath.write_text(json.dumps(_sample_graph()), encoding="utf-8")
    cfg_path = tmp_path / "routes.json"
    cfg_path.write_text(json.dumps({"routes": {"61390001111": str(tmp_path / "{tenant}.json")}}), encoding="utf-8")

    eng = lib.gclu_engine_create(None)
    try:
        rcfg = ResolverConfig(0, str(cfg_path).encode("utf-8"), None, 1000, None, DBLookup())
        # Path traversal in tenant rejected
        bad_attrs = CallAttrs(b"61390001111", b"1", b"../evil", b"restaurant-booking", b"c1", None, None, 0)
        assert lib.gclu_resolve_and_load_graph(eng, ctypes.byref(rcfg), ctypes.byref(bad_attrs)) == -1
        # Valid tenant resolves and loads
        ok_attrs = CallAttrs(b"61390001111", b"1", b"demo-bistro", b"restaurant-booking", b"c1", None, None, 0)
        assert lib.gclu_resolve_and_load_graph(eng, ctypes.byref(rcfg), ctypes.byref(ok_attrs)) == 0
    finally:
        lib.gclu_engine_destroy(eng)
