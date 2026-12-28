"""Compiler Graph Host & Retraining Microservice: SQLite WAL backend + fast in-memory multi-tenant cache."""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

from .ingest.audio import CallTranscript, CallTurn
from .ingest.markdown_kb import KBSection
from .models.graph_ir import CompiledGraphIR
from .stages.s1_domain_analysis import run_domain_analysis
from .stages.s2_decomposition import run_semantic_decomposition
from .stages.s4_linguistic_map import run_linguistic_mapping
from .stages.s5_verify import verify_graph_static

UI_PATH = Path(__file__).resolve().parent / "ui.html"


def _extract_utterances(call_transcripts: List[Any]) -> List[str]:
    """Extract utterance strings from bulk JSON transcripts, dicts, or plain strings."""
    utterances: List[str] = []
    for item in call_transcripts:
        if isinstance(item, str):
            txt = item.strip()
            if txt:
                try:
                    parsed = json.loads(txt)
                    utterances.extend(_extract_utterances([parsed]))
                except Exception:
                    for line in txt.splitlines():
                        line = line.strip()
                        if line:
                            utterances.append(line)
        elif isinstance(item, dict):
            if "turns" in item and isinstance(item["turns"], list):
                for t in item["turns"]:
                    if isinstance(t, dict) and t.get("text"):
                        utterances.append(str(t["text"]))
            if "calls" in item and isinstance(item["calls"], list):
                utterances.extend(_extract_utterances(item["calls"]))
            if "utterances" in item and isinstance(item["utterances"], list):
                utterances.extend(str(u) for u in item["utterances"] if u)
            if "text" in item and isinstance(item["text"], str):
                utterances.append(item["text"])
        elif isinstance(item, list):
            utterances.extend(_extract_utterances(item))
    return utterances


class GraphHostRegistry:
    """Fast in-memory multi-tenant graph cache backed by SQLite (WAL mode)."""

    def __init__(self, persist_dir: Optional[Path] = None, db_path: Optional[Path] = None) -> None:
        self._lock = threading.RLock()
        self._revisions: Dict[Tuple[str, str], Dict[str, Tuple[bytes, dict, str, dict]]] = {}
        self._active: Dict[Tuple[str, str], str] = {}
        self._routes: List[dict] = []
        self._tokens_by_tenant: Dict[str, str] = {}
        self._tenants: Dict[str, dict] = {}
        self._requests_total = 0
        self._hits_total = 0
        self._misses_total = 0

        if db_path is not None:
            self._db_path = db_path
        elif persist_dir is not None:
            self._db_path = persist_dir / "gclu_compiler.db"
        else:
            self._db_path = None

        self._conn: Optional[sqlite3.Connection] = None
        if self._db_path is not None:
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._init_schema()
            self._load_from_db()

    def _init_schema(self) -> None:
        assert self._conn is not None
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS tenants (
                tenant_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS graph_revisions (
                tenant_id TEXT NOT NULL,
                graph_id TEXT NOT NULL,
                revision TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                payload_json BLOB NOT NULL,
                nodes_count INTEGER NOT NULL,
                edges_count INTEGER NOT NULL,
                source TEXT NOT NULL,
                base_revision TEXT DEFAULT '',
                kb_sections_added INTEGER DEFAULT 0,
                utterances_added INTEGER DEFAULT 0,
                created_at REAL NOT NULL,
                PRIMARY KEY (tenant_id, graph_id, revision)
            );
            CREATE TABLE IF NOT EXISTS active_graphs (
                tenant_id TEXT NOT NULL,
                graph_id TEXT NOT NULL,
                active_revision TEXT NOT NULL,
                updated_at REAL NOT NULL,
                PRIMARY KEY (tenant_id, graph_id)
            );
            CREATE TABLE IF NOT EXISTS routing_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL,
                graph_id TEXT NOT NULL,
                match_json TEXT NOT NULL,
                created_at REAL NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tenant_id TEXT NOT NULL,
                graph_id TEXT NOT NULL,
                revision TEXT NOT NULL,
                action TEXT NOT NULL,
                detail TEXT DEFAULT '',
                created_at REAL NOT NULL
            );
            """
        )
        self._conn.commit()

    def _load_from_db(self) -> None:
        assert self._conn is not None
        cur = self._conn.cursor()
        for t_id, dname, cat in cur.execute("SELECT tenant_id, display_name, created_at FROM tenants"):
            self._tenants[t_id] = {"tenant_id": t_id, "display_name": dname, "created_at": cat}

        for row in cur.execute(
            "SELECT tenant_id, graph_id, revision, sha256, payload_json, nodes_count, edges_count, "
            "source, base_revision, kb_sections_added, utterances_added, created_at FROM graph_revisions"
        ):
            t_id, g_id, rev, sha, raw, nc, ec, src, brev, kba, ua, cat = row
            doc = json.loads(bytes(raw).decode("utf-8"))
            meta = {
                "created_at": cat,
                "nodes": nc,
                "edges": ec,
                "source": src,
                "base_revision": brev,
                "kb_sections_added": kba,
                "utterances_added": ua,
            }
            self._revisions.setdefault((t_id, g_id), {})[rev] = (bytes(raw), doc, sha, meta)

        for t_id, g_id, act_rev in cur.execute("SELECT tenant_id, graph_id, active_revision FROM active_graphs"):
            self._active[(t_id, g_id)] = act_rev

        for _, t_id, g_id, mjson in cur.execute("SELECT id, tenant_id, graph_id, match_json FROM routing_rules ORDER BY id"):
            self._routes.append({"tenant_id": t_id, "graph_id": g_id, "match": json.loads(mjson)})

    def _audit(self, tenant_id: str, graph_id: str, revision: str, action: str, detail: str = "") -> None:
        if self._conn is not None:
            self._conn.execute(
                "INSERT INTO audit_events (tenant_id, graph_id, revision, action, detail, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (tenant_id, graph_id, revision, action, detail, time.time()),
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def configure_auth(self, tokens_by_tenant: Optional[Dict[str, str]]) -> None:
        with self._lock:
            self._tokens_by_tenant = dict(tokens_by_tenant or {})

    def ensure_tenant(self, tenant_id: str, display_name: Optional[str] = None) -> dict:
        with self._lock:
            if tenant_id not in self._tenants:
                now = time.time()
                dname = display_name or tenant_id
                self._tenants[tenant_id] = {"tenant_id": tenant_id, "display_name": dname, "created_at": now}
                if self._conn is not None:
                    self._conn.execute(
                        "INSERT OR IGNORE INTO tenants (tenant_id, display_name, created_at) VALUES (?, ?, ?)",
                        (tenant_id, dname, now),
                    )
                    self._conn.commit()
            return self._tenants[tenant_id]

    def list_tenants(self) -> List[dict]:
        with self._lock:
            out = []
            for t_id, info in sorted(self._tenants.items()):
                g_count = sum(1 for (tid, _) in self._revisions if tid == t_id)
                out.append({**info, "graphs": g_count})
            return out

    def load_directory(self, graph_dir: Path) -> int:
        count = 0
        if not graph_dir.exists():
            return 0
        for p in sorted(graph_dir.glob("*.gclu.json")):
            self.register_graph_file(p, activate=True)
            count += 1
        return count

    def register_graph_file(self, path: Path, activate: bool = True) -> Tuple[str, str, str, str]:
        return self.register_graph_bytes(path.read_bytes(), activate=activate, metadata={"source": path.name})

    def register_graph_bytes(
        self,
        raw: bytes,
        activate: bool = True,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Tuple[str, str, str, str]:
        doc = json.loads(raw.decode("utf-8"))
        tenant_id = doc["tenant_id"]
        graph_id = doc["graph_id"]
        revision = doc.get("revision") or f"rev-{int(time.time())}"
        digest = hashlib.sha256(raw).hexdigest()
        now = time.time()
        meta = {
            "created_at": now,
            "nodes": len(doc.get("nodes", {})),
            "edges": len(doc.get("edges", [])),
            "source": "api",
            "base_revision": "",
            "kb_sections_added": 0,
            "utterances_added": 0,
            **(metadata or {}),
        }
        key = (tenant_id, graph_id)
        with self._lock:
            self.ensure_tenant(tenant_id)
            revs = self._revisions.setdefault(key, {})
            revs[revision] = (raw, doc, digest, meta)
            should_activate = activate or key not in self._active
            if should_activate:
                self._active[key] = revision
            if self._conn is not None:
                self._conn.execute(
                    "INSERT OR REPLACE INTO graph_revisions "
                    "(tenant_id, graph_id, revision, sha256, payload_json, nodes_count, edges_count, source, base_revision, kb_sections_added, utterances_added, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        tenant_id, graph_id, revision, digest, sqlite3.Binary(raw),
                        meta["nodes"], meta["edges"], str(meta["source"]), str(meta["base_revision"]),
                        int(meta["kb_sections_added"]), int(meta["utterances_added"]), now,
                    ),
                )
                if should_activate:
                    self._conn.execute(
                        "INSERT OR REPLACE INTO active_graphs (tenant_id, graph_id, active_revision, updated_at) VALUES (?, ?, ?, ?)",
                        (tenant_id, graph_id, revision, now),
                    )
                self._conn.commit()
                self._audit(tenant_id, graph_id, revision, "register", f"activate={should_activate}")
        return tenant_id, graph_id, revision, digest

    def activate_revision(self, tenant_id: str, graph_id: str, revision: str) -> bool:
        key = (tenant_id, graph_id)
        with self._lock:
            revs = self._revisions.get(key, {})
            if revision not in revs:
                return False
            self._active[key] = revision
            if self._conn is not None:
                self._conn.execute(
                    "INSERT OR REPLACE INTO active_graphs (tenant_id, graph_id, active_revision, updated_at) VALUES (?, ?, ?, ?)",
                    (tenant_id, graph_id, revision, time.time()),
                )
                self._conn.commit()
                self._audit(tenant_id, graph_id, revision, "activate", "live_switch")
            return True

    def get_revision(self, tenant_id: str, graph_id: str, revision: Optional[str] = None) -> Optional[Tuple[bytes, dict, str, dict]]:
        key = (tenant_id, graph_id)
        with self._lock:
            revs = self._revisions.get(key, {})
            target = revision or self._active.get(key)
            if not target or target not in revs:
                return None
            return revs[target]

    def retrain_graph(
        self,
        tenant_id: str,
        graph_id: str,
        new_revision: str,
        base_revision: Optional[str] = None,
        kb_markdown: Optional[List[str]] = None,
        call_transcripts: Optional[List[Any]] = None,
        auto_activate: bool = False,
    ) -> dict:
        entry = self.get_revision(tenant_id, graph_id, base_revision)
        if not entry:
            raise KeyError("base_graph_not_found")
        _, base_doc, _, _ = entry

        kb_list = [k for k in (kb_markdown or []) if k and k.strip()]
        utterances = _extract_utterances(call_transcripts or [])

        ir_dict = dict(base_doc)
        ir_dict["revision"] = new_revision
        ir = CompiledGraphIR.model_validate(ir_dict)

        sections = [KBSection(source=f"kb_{i}.md", heading="Retrain KB", content=txt) for i, txt in enumerate(kb_list)]
        transcripts = [
            CallTranscript(
                source="retrain_upload",
                turns=[CallTurn(speaker="caller", text=u) for u in utterances],
            )
        ] if utterances else []

        t0 = time.perf_counter()
        manifest = run_domain_analysis(None, sections, transcripts, ir.actions)
        _ = run_semantic_decomposition(None, manifest)
        ir = run_linguistic_mapping(None, ir, utterances)
        report = verify_graph_static(ir)
        compile_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        if not report.passed:
            return {
                "passed": False,
                "errors": report.errors,
                "warnings": report.warnings,
                "compile_ms": compile_ms,
            }

        pkg = ir.to_package_dict()
        raw = (json.dumps(pkg, indent=2) + "\n").encode("utf-8")
        _, _, rev, digest = self.register_graph_bytes(
            raw,
            activate=auto_activate,
            metadata={
                "source": "retrain",
                "base_revision": base_doc.get("revision", ""),
                "kb_sections_added": len(kb_list),
                "utterances_added": len(utterances),
            },
        )
        return {
            "passed": True,
            "tenant_id": tenant_id,
            "graph_id": graph_id,
            "revision": rev,
            "sha256": digest,
            "activated": auto_activate,
            "compile_ms": compile_ms,
            "warnings": report.warnings,
            "kb_sections_added": len(kb_list),
            "utterances_added": len(utterances),
        }

    def load_routes_file(self, routes_path: Path) -> int:
        if not routes_path.exists():
            return 0
        data = json.loads(routes_path.read_text(encoding="utf-8"))
        rules = data.get("rules", [])
        self.set_routes(rules)
        return len(rules)

    def set_routes(self, rules: List[dict]) -> None:
        with self._lock:
            self._routes = list(rules)
            if self._conn is not None:
                self._conn.execute("DELETE FROM routing_rules")
                now = time.time()
                for r in rules:
                    self._conn.execute(
                        "INSERT INTO routing_rules (tenant_id, graph_id, match_json, created_at) VALUES (?, ?, ?, ?)",
                        (r.get("tenant_id", ""), r.get("graph_id", ""), json.dumps(r.get("match", {})), now),
                    )
                self._conn.commit()

    def add_route(self, tenant_id: str, graph_id: str, match: dict) -> dict:
        rule = {"tenant_id": tenant_id, "graph_id": graph_id, "match": match}
        with self._lock:
            self._routes.append(rule)
            if self._conn is not None:
                self._conn.execute(
                    "INSERT INTO routing_rules (tenant_id, graph_id, match_json, created_at) VALUES (?, ?, ?, ?)",
                    (tenant_id, graph_id, json.dumps(match), time.time()),
                )
                self._conn.commit()
                self._audit(tenant_id, graph_id, "", "add_route", json.dumps(match))
        return rule

    def list_routes(self) -> List[dict]:
        with self._lock:
            return list(self._routes)

    def list_audit(self, limit: int = 25) -> List[dict]:
        with self._lock:
            if self._conn is None:
                return []
            rows = self._conn.execute(
                "SELECT tenant_id, graph_id, revision, action, detail, created_at FROM audit_events ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [
                {"tenant_id": r[0], "graph_id": r[1], "revision": r[2], "action": r[3], "detail": r[4], "created_at": r[5]}
                for r in rows
            ]

    def authorize(self, tenant_id: str, auth_header: Optional[str]) -> bool:
        with self._lock:
            if not self._tokens_by_tenant:
                return True
            expected = self._tokens_by_tenant.get(tenant_id)
            if not expected or not auth_header or not auth_header.startswith("Bearer "):
                return False
            return auth_header.split(" ", 1)[1].strip() == expected

    def resolve(
        self,
        did: str = "",
        ani: str = "",
        tenant: str = "",
        graph_id: str = "",
        headers: Optional[Dict[str, str]] = None,
    ) -> Optional[Tuple[bytes, dict, str]]:
        hdrs = {k.lower(): v for k, v in (headers or {}).items()}
        with self._lock:
            self._requests_total += 1

            def _get_active(t_id: str, g_id: str) -> Optional[Tuple[bytes, dict, str]]:
                key = (t_id, g_id)
                revs = self._revisions.get(key)
                act = self._active.get(key)
                if revs and act and act in revs:
                    raw, doc, digest, _ = revs[act]
                    return raw, doc, digest
                return None

            if tenant and graph_id:
                found = _get_active(tenant, graph_id)
                if found:
                    self._hits_total += 1
                    return found

            for rule in self._routes:
                m = rule.get("match", {})
                if "did" in m and m["did"] != did:
                    continue
                if "dnis" in m and m["dnis"] != did:
                    continue
                if "ani" in m and m["ani"] != ani:
                    continue
                if "ani_prefix" in m and not ani.startswith(m["ani_prefix"]):
                    continue
                if "tenant" in m and m["tenant"] != tenant:
                    continue
                if any(hdrs.get(hk.lower()) != hv for hk, hv in m.get("headers", {}).items()):
                    continue

                t_id = rule.get("tenant_id", tenant)
                g_id = rule.get("graph_id", graph_id)
                found = _get_active(t_id, g_id)
                if found:
                    self._hits_total += 1
                    return found

            if tenant and not graph_id:
                for (t_id, g_id) in self._revisions:
                    if t_id == tenant:
                        found = _get_active(t_id, g_id)
                        if found:
                            self._hits_total += 1
                            return found

            self._misses_total += 1
            return None

    def list_graphs(self, tenant_filter: Optional[str] = None) -> List[dict]:
        with self._lock:
            out: List[dict] = []
            for (t_id, g_id), revs in sorted(self._revisions.items()):
                if tenant_filter and t_id != tenant_filter:
                    continue
                act = self._active.get((t_id, g_id), "")
                if act in revs:
                    _, doc, digest, meta = revs[act]
                    out.append({
                        "tenant_id": t_id,
                        "graph_id": g_id,
                        "revision": act,
                        "sha256": digest,
                        "revision_count": len(revs),
                        "nodes": meta.get("nodes", len(doc.get("nodes", {}))),
                        "edges": meta.get("edges", len(doc.get("edges", []))),
                    })
            return out

    def list_revisions(self, tenant_id: str, graph_id: str) -> List[dict]:
        with self._lock:
            key = (tenant_id, graph_id)
            revs = self._revisions.get(key, {})
            act = self._active.get(key, "")
            return [
                {
                    "revision": rev,
                    "active": rev == act,
                    "sha256": digest,
                    **meta,
                }
                for rev, (_, _, digest, meta) in sorted(revs.items(), key=lambda kv: kv[1][3].get("created_at", 0), reverse=True)
            ]

    def metrics_text(self) -> str:
        with self._lock:
            total_revs = sum(len(r) for r in self._revisions.values())
            return (
                "# HELP gclu_graph_host_tenants_total Number of tenants registered\n"
                "# TYPE gclu_graph_host_tenants_total gauge\n"
                f"gclu_graph_host_tenants_total {len(self._tenants)}\n"
                "# HELP gclu_graph_host_loaded_graphs Number of active tenant graphs hosted\n"
                "# TYPE gclu_graph_host_loaded_graphs gauge\n"
                f"gclu_graph_host_loaded_graphs {len(self._revisions)}\n"
                "# HELP gclu_graph_host_total_revisions Total graph revisions stored in SQLite\n"
                "# TYPE gclu_graph_host_total_revisions gauge\n"
                f"gclu_graph_host_total_revisions {total_revs}\n"
                "# HELP gclu_graph_host_requests_total Total graph resolve requests\n"
                "# TYPE gclu_graph_host_requests_total counter\n"
                f"gclu_graph_host_requests_total {self._requests_total}\n"
                "# HELP gclu_graph_host_hits_total Successful graph resolutions\n"
                "# TYPE gclu_graph_host_hits_total counter\n"
                f"gclu_graph_host_hits_total {self._hits_total}\n"
                "# HELP gclu_graph_host_misses_total Unresolved graph requests\n"
                "# TYPE gclu_graph_host_misses_total counter\n"
                f"gclu_graph_host_misses_total {self._misses_total}\n"
            )


def create_graph_host_server(host: str, port: int, registry: GraphHostRegistry) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def _send_json(self, code: int, obj: Any) -> None:
            body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> Any:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 8 * 1024 * 1024:
                return None
            return json.loads(self.rfile.read(length).decode("utf-8"))

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path in ("/", "/ui"):
                if UI_PATH.exists():
                    body = UI_PATH.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self._send_json(404, {"error": "ui_not_found"})
                return
            if parsed.path == "/health":
                self._send_json(200, {"status": "ok", "graphs": len(registry.list_graphs()), "tenants": len(registry.list_tenants())})
                return
            if parsed.path == "/metrics":
                body = registry.metrics_text().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; version=0.0.4")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if parsed.path == "/v1/tenants":
                self._send_json(200, {"tenants": registry.list_tenants()})
                return
            if parsed.path == "/v1/routes":
                self._send_json(200, {"rules": registry.list_routes()})
                return
            if parsed.path == "/v1/audit":
                self._send_json(200, {"events": registry.list_audit()})
                return
            if parsed.path == "/v1/graphs":
                qs = parse_qs(parsed.query)
                tf = qs.get("tenant_id", [None])[0]
                self._send_json(200, {"graphs": registry.list_graphs(tenant_filter=tf)})
                return
            parts = [unquote(p) for p in parsed.path.strip("/").split("/")]
            if len(parts) == 5 and parts[0] == "v1" and parts[1] == "graphs" and parts[4] == "revisions":
                revs = registry.list_revisions(parts[2], parts[3])
                self._send_json(200, {"tenant_id": parts[2], "graph_id": parts[3], "revisions": revs})
                return
            if len(parts) == 6 and parts[0] == "v1" and parts[1] == "graphs" and parts[4] == "revisions":
                entry = registry.get_revision(parts[2], parts[3], parts[5])
                if not entry:
                    self._send_json(404, {"error": "revision_not_found"})
                    return
                raw, _, _, _ = entry
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            if parsed.path == "/v1/graphs/resolve":
                qs = parse_qs(parsed.query)
                did = qs.get("did", qs.get("dnis", [""]))[0]
                ani = qs.get("ani", [""])[0]
                tenant = qs.get("tenant", [""])[0]
                graph_id = qs.get("graph_id", qs.get("graph", [""]))[0]
                hdrs = {k: v for k, v in self.headers.items()}
                found = registry.resolve(did=did, ani=ani, tenant=tenant, graph_id=graph_id, headers=hdrs)
                if not found:
                    self._send_json(404, {"error": "graph_not_found"})
                    return
                raw, doc, digest = found
                if not registry.authorize(doc["tenant_id"], self.headers.get("Authorization")):
                    self._send_json(401, {"error": "unauthorized"})
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("X-GCLU-SHA256", digest)
                self.send_header("X-GCLU-Tenant", doc["tenant_id"])
                self.send_header("X-GCLU-Graph", doc["graph_id"])
                self.send_header("X-GCLU-Revision", doc.get("revision", ""))
                self.end_headers()
                self.wfile.write(raw)
                return
            self._send_json(404, {"error": "not_found"})

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path == "/v1/tenants":
                body = self._read_json_body()
                if not body or not body.get("tenant_id"):
                    self._send_json(400, {"error": "missing_tenant_id"})
                    return
                t = registry.ensure_tenant(body["tenant_id"], body.get("display_name"))
                self._send_json(200, t)
                return

            if parsed.path == "/v1/routes":
                body = self._read_json_body()
                if not body or not body.get("tenant_id") or not body.get("graph_id"):
                    self._send_json(400, {"error": "missing_tenant_or_graph"})
                    return
                r = registry.add_route(body["tenant_id"], body["graph_id"], body.get("match", {}))
                self._send_json(200, r)
                return

            if parsed.path == "/v1/graphs/publish":
                length = int(self.headers.get("Content-Length", "0"))
                if length <= 0 or length > 4 * 1024 * 1024:
                    self._send_json(400, {"error": "invalid_length"})
                    return
                raw = self.rfile.read(length)
                t_id, g_id, rev, digest = registry.register_graph_bytes(raw, activate=True)
                self._send_json(200, {"tenant_id": t_id, "graph_id": g_id, "revision": rev, "sha256": digest})
                return

            parts = [unquote(p) for p in parsed.path.strip("/").split("/")]
            if len(parts) == 5 and parts[0] == "v1" and parts[1] == "graphs" and parts[4] == "activate":
                body = self._read_json_body()
                if not body or "revision" not in body:
                    self._send_json(400, {"error": "missing_revision"})
                    return
                ok = registry.activate_revision(parts[2], parts[3], body["revision"])
                if not ok:
                    self._send_json(404, {"error": "revision_not_found"})
                    return
                self._send_json(200, {"status": "activated", "tenant_id": parts[2], "graph_id": parts[3], "revision": body["revision"]})
                return

            if len(parts) == 5 and parts[0] == "v1" and parts[1] == "graphs" and parts[4] == "retrain":
                body = self._read_json_body()
                if not body or not body.get("new_revision"):
                    self._send_json(400, {"error": "missing_new_revision"})
                    return
                try:
                    res = registry.retrain_graph(
                        tenant_id=parts[2],
                        graph_id=parts[3],
                        new_revision=body["new_revision"],
                        base_revision=body.get("base_revision"),
                        kb_markdown=body.get("kb_markdown", []),
                        call_transcripts=body.get("call_transcripts", []),
                        auto_activate=bool(body.get("auto_activate", False)),
                    )
                    self._send_json(200 if res.get("passed") else 422, res)
                except KeyError:
                    self._send_json(404, {"error": "base_graph_not_found"})
                return

            self._send_json(404, {"error": "not_found"})

    return ThreadingHTTPServer((host, port), Handler)


def main() -> None:
    host = os.environ.get("GCLU_HOST_BIND", "0.0.0.0")
    port = int(os.environ.get("GCLU_HOST_PORT", "8070"))
    graph_dir = Path(os.environ.get("GCLU_GRAPH_DIR", "/app/graphs"))
    routes_file = Path(os.environ.get("GCLU_ROUTES_FILE", "/app/routes.json"))
    db_path = Path(os.environ.get("GCLU_DB_PATH", "/app/data/gclu_compiler.db"))

    reg = GraphHostRegistry(db_path=db_path)
    n_g = reg.load_directory(graph_dir)
    n_r = reg.load_routes_file(routes_file)
    srv = create_graph_host_server(host, port, reg)
    print(f"Compiler Graph Host + UI listening on {host}:{port} (db={db_path}, graphs={n_g}, routes={n_r})", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
