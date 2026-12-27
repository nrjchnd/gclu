from __future__ import annotations

from typing import Dict
from ..models.graph_ir import ActionDef, CompiledGraphIR
from ..providers.base import LLMProvider
from .s1_domain_analysis import DomainManifest
from .s2_decomposition import SemanticDecomposition


def run_graph_generation(
    provider: LLMProvider | None,
    graph_id: str,
    tenant_id: str,
    revision: str,
    manifest: DomainManifest,
    decomp: SemanticDecomposition,
    actions: Dict[str, ActionDef],
) -> CompiledGraphIR:
    if provider is None:
        raise RuntimeError("Stage 3 requires an LLMProvider or a pre-supplied CompiledGraphIR")

    user_prompt = (
        f"Generate a complete CompiledGraphIR (spec_version='0.3', graph_id='{graph_id}', "
        f"tenant_id='{tenant_id}', revision='{revision}') with recovery and escalation nodes.\n\n"
        f"Manifest:\n{manifest.model_dump_json()}\n\n"
        f"Decomposition:\n{decomp.model_dump_json()}\n\n"
        f"Actions:\n{ {k: v.model_dump() for k, v in actions.items()} }"
    )
    return provider.complete_model(
        "You are a GCLU Stage 3 Graph Generator. Construct a valid directed conversation graph.",
        user_prompt,
        CompiledGraphIR,
    )
