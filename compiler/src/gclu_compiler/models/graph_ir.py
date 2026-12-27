from __future__ import annotations

import json
import math
from importlib.resources import files
from pathlib import Path
from typing import Dict, List, Literal, Optional
import jsonschema
from pydantic import BaseModel, Field, StrictFloat, StrictInt, model_validator


class EntityDef(BaseModel):
    type: Literal["string", "integer", "number", "boolean", "date", "time", "enum", "identifier"]
    pattern: Optional[str] = None
    values: Optional[List[str]] = None
    dtmf_pattern: Optional[str] = None
    minimum: Optional[StrictInt | StrictFloat] = None
    maximum: Optional[StrictInt | StrictFloat] = None
    locale: Optional[str] = None

    @model_validator(mode="after")
    def validate_range(self) -> "EntityDef":
        if (self.minimum is not None or self.maximum is not None) and self.type not in ("integer", "number"):
            raise ValueError("minimum and maximum are only valid for integer and number entities")
        for name in ("minimum", "maximum"):
            value = getattr(self, name)
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError(f"{name} must be a finite JSON number")
        if self.type == "integer":
            for name in ("minimum", "maximum"):
                value = getattr(self, name)
                if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
                    raise ValueError(f"{name} must be an integer for integer entities")
        if self.minimum is not None and self.maximum is not None and self.minimum > self.maximum:
            raise ValueError("minimum must not exceed maximum")
        return self


class ActionDef(BaseModel):
    type: Literal["http_api", "db_query", "transfer", "notify", "internal"]
    endpoint: Optional[str] = None
    method: Optional[str] = None
    required_entities: List[str] = Field(default_factory=list)
    timeout_ms: int = Field(default=2000, ge=100)
    max_retries: int = Field(default=1, ge=0)


class NodeDef(BaseModel):
    kind: Literal["entry", "decision", "collect", "clarify", "action", "subgraph", "recovery", "terminal"]
    prompt: Optional[str] = None
    audio_ref: Optional[str] = None
    barge_in: bool = True
    max_retries: int = Field(default=2, ge=0)
    action_id: Optional[str] = None
    subgraph_id: Optional[str] = None
    semantic_summary: Optional[str] = None


class EdgeExpressions(BaseModel):
    exact: List[str] = Field(default_factory=list)
    synonyms: List[str] = Field(default_factory=list)
    patterns: List[str] = Field(default_factory=list)
    dtmf: List[str] = Field(default_factory=list)


class EdgeDef(BaseModel):
    id: str
    from_node: str = Field(alias="from")
    to_node: str = Field(alias="to")
    priority: int = Field(default=100, strict=True)
    expressions: EdgeExpressions = Field(default_factory=EdgeExpressions)
    extract_entities: List[str] = Field(default_factory=list)
    clear_entities: List[str] = Field(default_factory=list)
    guards: List[str] = Field(default_factory=list)
    requires_confirmation: bool = Field(default=False, strict=True)

    model_config = {"populate_by_name": True}


class CompiledGraphIR(BaseModel):
    spec_version: Literal["0.3"] = "0.3"
    graph_id: str
    revision: str
    tenant_id: str
    locale: str = "en-AU"
    entry_node: str
    entities: Dict[str, EntityDef] = Field(default_factory=dict)
    actions: Dict[str, ActionDef] = Field(default_factory=dict)
    nodes: Dict[str, NodeDef]
    edges: List[EdgeDef]

    def to_package_dict(self) -> dict:
        return self.model_dump(by_alias=True, exclude_none=True)


def validate_against_schema(package: dict, schema_path: Optional[Path] = None) -> None:
    if schema_path is None:
        resource = files("gclu_compiler").joinpath("schema", "gclu-graph.schema.json")
        # Editable installations expose the canonical schema beside src/.
        if not resource.is_file() and Path(__file__).resolve().parents[2].name == "src":
            resource = Path(__file__).resolve().parents[3] / "schema" / "gclu-graph.schema.json"
        schema_text = resource.read_text(encoding="utf-8")
    else:
        schema_text = Path(schema_path).read_text(encoding="utf-8")
    schema = json.loads(schema_text)
    jsonschema.validate(instance=package, schema=schema)
