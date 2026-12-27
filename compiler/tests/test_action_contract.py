from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest


ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "modules" / "common" / "action-contract.schema.json"
FIXTURE_PATH = ROOT / "conformance" / "fixtures" / "actions" / "contracts.json"


@pytest.fixture(scope="module")
def contract_data() -> tuple[dict[str, object], dict[str, object]]:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    fixtures = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    return schema, fixtures


def test_action_contract_schema_fixture_vectors(contract_data: tuple[dict[str, object], dict[str, object]]) -> None:
    schema, fixtures = contract_data
    validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
    for vector in fixtures["valid"]:
        validator.validate(vector["message"])
    for vector in fixtures["invalid"]:
        with pytest.raises(jsonschema.ValidationError):
            validator.validate(vector["message"])


def test_result_outcomes_keep_success_payload_exclusive(contract_data: tuple[dict[str, object], dict[str, object]]) -> None:
    schema, _ = contract_data
    validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
    base = {
        "contract_version": "1.0", "message_type": "result", "tenant_id": "t", "graph_id": "g",
        "revision": "r", "operation_id": "op", "correlation_id": "call",
    }
    for outcome in ("pending", "rejected", "unknown"):
        validator.validate({**base, "outcome": outcome})
        with pytest.raises(jsonschema.ValidationError):
            validator.validate({**base, "outcome": outcome, "outputs": {"ok": True}})
    validator.validate({**base, "outcome": "confirmed", "outputs": {"ok": True}})
    with pytest.raises(jsonschema.ValidationError):
        validator.validate({**base, "outcome": "confirmed"})


def test_unknown_fields_and_non_utc_deadlines_rejected(contract_data: tuple[dict[str, object], dict[str, object]]) -> None:
    schema, fixtures = contract_data
    validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
    request = fixtures["valid"][0]["message"]
    with pytest.raises(jsonschema.ValidationError):
        validator.validate({**request, "surprise": True})
    with pytest.raises(jsonschema.ValidationError):
        validator.validate({**request, "deadline": "tomorrow"})
