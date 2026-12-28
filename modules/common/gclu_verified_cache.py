"""Verified package cache with TTL expiry and explicit offline policy (D09)."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import time
from typing import Any, Callable, Dict, Optional


@dataclass
class CacheEntry:
    tenant_id: str
    graph_id: str
    revision: str
    sha256: str
    package_bytes: bytes
    fetched_at: float
    ttl_s: float


class VerifiedPackageCache:
    def __init__(self, cache_dir: Path, *, offline_policy: str = "online_only") -> None:
        if offline_policy not in ("online_only", "allow_stale_offline", "strict_verified"):
            raise ValueError(f"Unknown offline_policy: {offline_policy}")
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.offline_policy = offline_policy
        self._entries: Dict[str, CacheEntry] = {}

    def _key(self, tenant_id: str, graph_id: str, revision: str) -> str:
        return f"{tenant_id}:{graph_id}:{revision}"

    def put(self, tenant_id: str, graph_id: str, revision: str, package_bytes: bytes, expected_sha256: str, ttl_s: float = 300.0, now: Optional[float] = None) -> CacheEntry:
        actual = hashlib.sha256(package_bytes).hexdigest()
        if actual != expected_sha256:
            raise ValueError("cache_digest_mismatch")
        graph = json.loads(package_bytes.decode("utf-8"))
        if graph.get("tenant_id") != tenant_id or graph.get("graph_id") != graph_id or graph.get("revision") != revision:
            raise ValueError("cache_identity_mismatch")
        entry = CacheEntry(
            tenant_id=tenant_id,
            graph_id=graph_id,
            revision=revision,
            sha256=actual,
            package_bytes=package_bytes,
            fetched_at=now if now is not None else time.time(),
            ttl_s=ttl_s,
        )
        self._entries[self._key(tenant_id, graph_id, revision)] = entry
        return entry

    def get(
        self,
        tenant_id: str,
        graph_id: str,
        revision: str,
        *,
        fetcher: Optional[Callable[[], tuple[bytes, str]]] = None,
        now: Optional[float] = None,
    ) -> bytes:
        ts = now if now is not None else time.time()
        key = self._key(tenant_id, graph_id, revision)
        entry = self._entries.get(key)
        if entry is not None:
            fresh = (ts - entry.fetched_at) <= entry.ttl_s
            if fresh:
                return entry.package_bytes
            if fetcher is None:
                if self.offline_policy == "allow_stale_offline":
                    return entry.package_bytes
                raise RuntimeError("cache_stale_and_origin_unreachable")

        if fetcher is None:
            raise RuntimeError("cache_miss_and_origin_unreachable")

        try:
            pkg_bytes, sha = fetcher()
            return self.put(tenant_id, graph_id, revision, pkg_bytes, sha, now=ts).package_bytes
        except Exception:
            if entry is not None and self.offline_policy == "allow_stale_offline":
                return entry.package_bytes
            raise
