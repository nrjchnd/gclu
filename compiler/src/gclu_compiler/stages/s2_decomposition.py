from __future__ import annotations

from typing import Dict, List
from pydantic import BaseModel, Field
from ..models.graph_ir import EntityDef
from ..providers.base import LLMProvider
from .s1_domain_analysis import DomainManifest


class SemanticDecomposition(BaseModel):
    intents: List[str] = Field(default_factory=list)
    entities: Dict[str, EntityDef] = Field(default_factory=dict)
    outcomes: List[str] = Field(default_factory=list)


def run_semantic_decomposition(
    provider: LLMProvider | None,
    manifest: DomainManifest,
) -> SemanticDecomposition:
    if provider is None:
        return SemanticDecomposition(
            intents=manifest.caller_intents,
            entities={},
            outcomes=["completed", "escalated"],
        )
    return provider.complete_model(
        "You are a GCLU Stage 2 Semantic Decomposer. Extract atomic intents, typed entities, and terminal outcomes.",
        manifest.model_dump_json(indent=2),
        SemanticDecomposition,
    )
