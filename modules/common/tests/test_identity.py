from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "modules" / "common"))

from gclu_config_resolver import CallContext, _check, _headers, resolve_from_flat_file, resolve_from_sqlite_db


def identity(**changes: str) -> dict[str, str]:
    result = {
        "tenant_id": "tenant-a", "did": "+15550001", "graph_id": "graph-a",
        "environment": "prod", "revision": "r7", "package_digest": "sha256:" + "a" * 64,
    }
    result.update(changes)
    return result


def test_all_applicable_flat_routes_checked_before_did_priority(tmp_path: Path) -> None:
    graph = identity()
    graph_path = tmp_path / "graph.json"
    graph_path.write_text(json.dumps(graph), encoding="utf-8")
    config = tmp_path / "routes.json"
    config.write_text(json.dumps({"routes": {
        "+15550001": {**identity(tenant_id="tenant-b"), "path": str(graph_path)},
        "tenant-a": {**identity(), "path": str(graph_path)},
    }}), encoding="utf-8")
    ctx = CallContext(did="+15550001", tenant="tenant-a")
    with pytest.raises(ValueError, match="identity_conflict"):
        resolve_from_flat_file(config, ctx, identity())


def test_all_matching_string_paths_checked_before_did_priority(tmp_path: Path) -> None:
    good = tmp_path / "good.json"
    bad = tmp_path / "bad.json"
    good.write_text(json.dumps(identity()), encoding="utf-8")
    bad.write_text(json.dumps(identity(graph_id="graph-other")), encoding="utf-8")
    config = tmp_path / "routes.json"
    config.write_text(json.dumps({"routes": {"+15550001": str(good), "tenant-a": str(bad)}}), encoding="utf-8")
    with pytest.raises(ValueError, match="identity_conflict"):
        resolve_from_flat_file(config, CallContext(did="+15550001", tenant="tenant-a"), identity())


def test_empty_identity_never_uses_default(tmp_path: Path) -> None:
    config = tmp_path / "routes.json"
    config.write_text(json.dumps({"routes": {"default": "missing.json", "": "bad.json"}}), encoding="utf-8")
    with pytest.raises(ValueError, match="no_usable_identity_key"):
        resolve_from_flat_file(config, CallContext(), identity(tenant_id="", did=""))


def test_candidate_metadata_must_match_every_pinned_field() -> None:
    with pytest.raises(ValueError, match="identity_conflict"):
        _check(identity(revision="r6"), identity())


def test_sqlite_checks_tenant_row_and_all_matches(tmp_path: Path) -> None:
    import sqlite3

    db = tmp_path / "routes.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE gclu_routes (did TEXT, tenant TEXT, graph_json TEXT)")
    conn.execute("INSERT INTO gclu_routes VALUES (?, ?, ?)", ("+15550001", "tenant-b", json.dumps(identity())))
    conn.commit()
    conn.close()
    with pytest.raises(ValueError, match="identity_conflict"):
        resolve_from_sqlite_db(db, CallContext(did="+15550001", tenant="tenant-a"), identity())


def test_metadata_header_allowlist_canonicalizes_and_rejects_bad_headers() -> None:
    assert _headers({"x-request-id": "req-1", "X-Unknown": "ignored"}) == {"X-Request-ID": "req-1"}
    with pytest.raises(ValueError, match="duplicate header"):
        _headers({"X-Request-ID": "a", "x-request-id": "b"})
    with pytest.raises(ValueError, match="malformed header"):
        _headers({"X-Trace-ID": "bad\nvalue"})


def test_trusted_template_fields_are_bound_before_expansion(tmp_path):
    route = tmp_path / "routes.json"
    route.write_text(json.dumps({"routes": {"tenant-a": "{tenant}-{header.x-request-id}.json"}}))
    (tmp_path / "tenant-a-r1.json").write_text(json.dumps(identity()))
    ctx = CallContext(headers={"X-Request-ID": "r1"})
    assert resolve_from_flat_file(route, ctx, identity()) == identity()
    ctx.headers["X-Request-ID"] = "../other"
    with pytest.raises(ValueError, match="path component"):
        resolve_from_flat_file(route, ctx, identity())
