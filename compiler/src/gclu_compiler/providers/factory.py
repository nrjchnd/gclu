from __future__ import annotations

from pathlib import Path
from typing import Any, Dict
import yaml
from .anthropic import AnthropicProvider
from .base import LLMProvider
from .gemini import GeminiProvider
from .ollama import OllamaProvider
from .openai import OpenAIProvider


def load_provider_from_config(config_path: Path, profile_name: str | None = None, role: str = "reasoning") -> LLMProvider:
    cfg: Dict[str, Any] = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    prof_key = profile_name or cfg.get("default_profile", "gemini")
    prof = cfg["profiles"][prof_key]
    provider = prof["provider"]
    model = prof["models"][role]
    temp = float(prof.get("temperature", 0.1))

    if provider == "gemini":
        return GeminiProvider(model=model, temperature=temp)
    if provider == "openai":
        return OpenAIProvider(model=model, temperature=temp)
    if provider == "anthropic":
        return AnthropicProvider(model=model, temperature=temp)
    if provider == "ollama":
        return OllamaProvider(model=model, base_url=prof.get("default_base_url"), temperature=temp)
    raise ValueError(f"Unsupported provider: {provider}")
