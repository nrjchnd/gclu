from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Literal, Optional
import jsonschema
from pydantic import BaseModel, Field


class EntityDef(BaseModel):
    type: Literal["string", "integer", "number", "boolean", "date", "time", "enum", "identifier"]
    pattern: Optional[str] = None
    values: Optional[List[str]] = None
    dtmf_pattern: Optional[str] = None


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
    priority: int = 100
    expressions: EdgeExpressions = Field(default_factory=EdgeExpressions)
    extract_entities: List[str] = Field(default_factory=list)
    guards: List[str] = Field(default_factory=list)
    requires_confirmation: bool = False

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
        schema_path = Path(__file__).resolve().parents[3] / "schema" / "gclu-graph.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    jsonschema.validate(instance=package, schema=schema)
