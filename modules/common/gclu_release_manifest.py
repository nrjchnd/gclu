"""Trusted release manifest signing and verification (D06)."""
from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any, Collection, Dict


def sign_release_manifest(
    *,
    tenant_id: str,
    environment: str,
    graph_id: str,
    revision: str,
    package_bytes: bytes,
    issuer: str,
    secret_key: bytes,
) -> Dict[str, Any]:
    digest = hashlib.sha256(package_bytes).hexdigest()
    payload = {
        "tenant_id": tenant_id,
        "environment": environment,
        "graph_id": graph_id,
        "revision": revision,
        "sha256": digest,
        "issuer": issuer,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    sig = hmac.new(secret_key, canonical, hashlib.sha256).hexdigest()
    return {**payload, "signature": sig}


def verify_release_manifest(
    manifest: Dict[str, Any],
    package_bytes: bytes,
    *,
    trusted_issuers: Collection[str],
    expected_tenant: str,
    expected_environment: str,
    secret_key: bytes,
) -> None:
    issuer = manifest.get("issuer", "")
    if issuer not in trusted_issuers:
        raise ValueError("untrusted_issuer")
    if manifest.get("tenant_id") != expected_tenant:
        raise ValueError("tenant_mismatch")
    if manifest.get("environment") != expected_environment:
        raise ValueError("environment_mismatch")

    actual_sha = hashlib.sha256(package_bytes).hexdigest()
    if manifest.get("sha256") != actual_sha:
        raise ValueError("package_digest_mismatch")

    sig = manifest.get("signature", "")
    payload = {k: manifest[k] for k in ("tenant_id", "environment", "graph_id", "revision", "sha256", "issuer") if k in manifest}
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    expected_sig = hmac.new(secret_key, canonical, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        raise ValueError("invalid_manifest_signature")

    graph = json.loads(package_bytes.decode("utf-8"))
    if graph.get("tenant_id") != expected_tenant or graph.get("graph_id") != manifest.get("graph_id") or graph.get("revision") != manifest.get("revision"):
        raise ValueError("package_identity_mismatch")
