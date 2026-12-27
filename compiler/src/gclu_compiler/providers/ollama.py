from __future__ import annotations

import json
import os
from typing import Any, Dict
import httpx
from .base import LLMProvider


class OllamaProvider(LLMProvider):
    provider_name = "ollama"

    def __init__(self, model: str = "qwen2.5:7b", base_url: str | None = None, temperature: float = 0.1) -> None:
        super().__init__(model=model, temperature=temperature)
        self.base_url = (base_url or os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")).rstrip("/")

    def complete_json(self, system_prompt: str, user_prompt: str, schema: Dict[str, Any]) -> Dict[str, Any]:
        payload = {
            "model": self.model,
            "format": "json",
            "stream": False,
            "options": {"temperature": self.temperature},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        resp = httpx.post(f"{self.base_url}/api/chat", json=payload, timeout=120.0)
        resp.raise_for_status()
        content = resp.json()["message"]["content"]
        return json.loads(content)
