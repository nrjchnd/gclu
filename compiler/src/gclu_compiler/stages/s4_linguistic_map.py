from __future__ import annotations

from typing import Dict, List
from pydantic import BaseModel, Field
from ..models.graph_ir import CompiledGraphIR, EdgeExpressions
from ..providers.base import LLMProvider


class LinguisticExpansions(BaseModel):
    edge_expressions: Dict[str, EdgeExpressions] = Field(default_factory=dict)


def run_linguistic_mapping(
    provider: LLMProvider | None,
    graph: CompiledGraphIR,
    caller_utterances: List[str] | None = None,
) -> CompiledGraphIR:
    """Enrich graph edges with normalised expressions, synonyms, and patterns."""
    if provider is None:
        for edge in graph.edges:
            edge.expressions.exact = sorted({e.strip().lower() for e in edge.expressions.exact if e.strip()})
            edge.expressions.synonyms = sorted({s.strip().lower() for s in edge.expressions.synonyms if s.strip()})
        return graph

    expansions = provider.complete_model(
        "You are a GCLU Stage 4 Linguistic Mapper. Expand exact phrases, synonyms, and regex patterns for each edge.",
        f"Graph:\n{graph.model_dump_json()}\n\nObserved caller utterances: {caller_utterances or []}",
        LinguisticExpansions,
    )
    for edge in graph.edges:
        if edge.id in expansions.edge_expressions:
            ext = expansions.edge_expressions[edge.id]
            edge.expressions.exact = sorted(set(edge.expressions.exact + ext.exact))
            edge.expressions.synonyms = sorted(set(edge.expressions.synonyms + ext.synonyms))
            edge.expressions.patterns = sorted(set(edge.expressions.patterns + ext.patterns))
            edge.expressions.dtmf = sorted(set(edge.expressions.dtmf + ext.dtmf))
    return graph
