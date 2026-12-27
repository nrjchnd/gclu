from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from gclu_compiler.models.graph_ir import CompiledGraphIR, EdgeDef, EntityDef, validate_against_schema


ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("example", ["restaurant-booking.gclu.json", "order-status-ivr.gclu.json"])
def test_existing_examples_round_trip(example: str) -> None:
    package = json.loads((ROOT / "modules" / "examples" / example).read_text(encoding="utf-8"))
    graph = CompiledGraphIR.model_validate(package)
    round_trip = graph.to_package_dict()
    assert CompiledGraphIR.model_validate(round_trip).to_package_dict() == round_trip
    validate_against_schema(round_trip, ROOT / "compiler" / "schema" / "gclu-graph.schema.json")


@pytest.mark.parametrize(
    ("entity_type", "kwargs"),
    [
        ("integer", {"minimum": 1, "maximum": 12}),
        ("number", {"minimum": 0.5, "maximum": 9.5, "locale": "en-AU"}),
        ("time", {"locale": "en-AU", "pattern": r"^([0-9]{1,2})(:[0-9]{2})?\s*(am|pm)?$"}),
    ],
)
def test_entity_contract_fields(entity_type: str, kwargs: dict[str, object]) -> None:
    entity = EntityDef(type=entity_type, **kwargs)
    assert entity.model_dump(exclude_none=True)["type"] == entity_type


@pytest.mark.parametrize(
    "payload",
    [
        {"type": "integer", "minimum": 1.5},
        {"type": "integer", "minimum": 8, "maximum": 2},
        {"type": "time", "minimum": 1},
        {"type": "number", "minimum": True},
        {"type": "number", "maximum": "10"},
        {"type": "number", "minimum": float("inf")},
    ],
)
def test_invalid_entity_constraints_are_rejected(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        EntityDef.model_validate(payload)


@pytest.mark.parametrize("priority", [True, 1.0, "1"])
def test_priority_requires_json_integer(priority: object) -> None:
    with pytest.raises(ValidationError):
        EdgeDef.model_validate({"id": "e", "from": "a", "to": "b", "priority": priority})


def test_confirmation_and_dtmf_contract_round_trips() -> None:
    edge = EdgeDef.model_validate(
        {
            "id": "e_confirm",
            "from": "confirm",
            "to": "action",
            "requires_confirmation": True,
            "expressions": {"dtmf": ["1"]},
        }
    )
    assert edge.requires_confirmation is True
    assert edge.expressions.dtmf == ["1"]
    assert edge.model_dump(by_alias=True, exclude_none=True)["requires_confirmation"] is True
