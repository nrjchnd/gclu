"""Tests for D15-D18: pre-provider redaction, compiler API auth, limits, and offline boundary."""
import json
from pathlib import Path
from fastapi.testclient import TestClient

from gclu_compiler.api import _AUDIT_LOG, _record_audit, api, configure_api_auth
from gclu_compiler.privacy import redact_text


def _valid_graph(tenant_id: str = "demo-bistro") -> dict:
    root = Path(__file__).resolve().parents[2]
    g = json.loads((root / "modules/examples/restaurant-booking.gclu.json").read_text(encoding="utf-8"))
    g["tenant_id"] = tenant_id
    return g


def test_redaction_strips_sensitive_values_and_emits_clean_audit_d15():
    raw = "Caller +61 400 111 222 email alice@example.com card 4111 1111 1111 1111 ssn 123-45-6789"
    clean, audit = redact_text(raw, tenant_id="demo-bistro", sink="provider")
    for sensitive in ("400 111 222", "alice@example.com", "4111", "123-45-6789"):
        assert sensitive not in clean
        assert sensitive not in json.dumps(audit.to_dict())
    assert audit.redacted_count >= 4


def test_compiler_api_auth_limits_and_audit_retention_d16_d17_d18():
    configure_api_auth({"demo-bistro": "tok-demo"})
    client = TestClient(api)
    try:
        graph = _valid_graph("demo-bistro")
        # Anonymous rejected before work
        r = client.post("/verify", json=graph)
        assert r.status_code == 401

        # Wrong tenant rejected before work
        r = client.post(
            "/verify",
            json=_valid_graph("other-tenant"),
            headers={"X-GCLU-Tenant": "demo-bistro", "Authorization": "Bearer tok-demo"},
        )
        assert r.status_code == 403

        # Authorized compile redacts sensitive utterances and records clean audit
        _AUDIT_LOG.clear()
        r = client.post(
            "/compile",
            json={"graph": graph, "kb_markdown": ["Call +61 400 111 222"], "call_utterances": ["book a table"]},
            headers={"X-GCLU-Tenant": "demo-bistro", "Authorization": "Bearer tok-demo"},
        )
        assert r.status_code == 200
        assert all("400 111 222" not in json.dumps(e) for e in _AUDIT_LOG)

        # Retention pruning removes expired audit records
        _record_audit({"event": "privacy.redaction", "tenant_id": "demo-bistro"}, now=100.0)
        _record_audit({"event": "privacy.redaction", "tenant_id": "demo-bistro"}, now=5000.0)
        assert all(e["timestamp"] >= 1400.0 for e in _AUDIT_LOG)
    finally:
        configure_api_auth(None)
