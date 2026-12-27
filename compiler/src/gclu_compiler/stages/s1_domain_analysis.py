from __future__ import annotations

from typing import Dict, List
from pydantic import BaseModel, Field
from ..ingest.audio import CallTranscript
from ..ingest.markdown_kb import KBSection
from ..models.graph_ir import ActionDef
from ..providers.base import LLMProvider


class DomainManifest(BaseModel):
    domain_name: str
    objectives: List[str] = Field(default_factory=list)
    caller_intents: List[str] = Field(default_factory=list)
    constraints: List[str] = Field(default_factory=list)


def run_domain_analysis(
    provider: LLMProvider | None,
    kb_sections: List[KBSection],
    transcripts: List[CallTranscript],
    actions: Dict[str, ActionDef],
) -> DomainManifest:
    if provider is None:
        return DomainManifest(
            domain_name="compiled-domain",
            objectives=[s.heading for s in kb_sections],
            caller_intents=[t.text for tr in transcripts for t in tr.turns if t.speaker == "caller"][:20],
            constraints=[f"action:{k}" for k in actions],
        )

    kb_text = "\n\n".join(f"## {s.heading}\n{s.content}" for s in kb_sections)
    call_text = "\n".join(f"[{tr.source}] {t.speaker}: {t.text}" for tr in transcripts for t in tr.turns)
    user_prompt = (
        f"Analyse this domain.\n\nKB:\n{kb_text}\n\nCall Samples:\n{call_text}\n\n"
        f"Actions: {list(actions.keys())}"
    )
    return provider.complete_model(
        "You are a GCLU Stage 1 Domain Analyst. Extract objectives, caller intents, and constraints.",
        user_prompt,
        DomainManifest,
    )
