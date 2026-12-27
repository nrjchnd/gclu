from __future__ import annotations

import json
import os
from typing import Any, Dict
import httpx
from .base import LLMProvider


class AnthropicProvider(LLMProvider):
    provider_name = "anthropic"

    def __init__(self, model: str = "claude-sonnet-4-20250514", api_key: str | None = None, temperature: float = 0.1) -> None:
        super().__init__(model=model, temperature=temperature)
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")

    def complete_json(self, system_prompt: str, user_prompt: str, schema: Dict[str, Any]) -> Dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")
        payload = {
            "model": self.model,
            "max_tokens": 4096,
            "temperature": self.temperature,
            "system": system_prompt + "\nReturn ONLY valid JSON.",
            "messages": [{"role": "user", "content": user_prompt}],
        }
        resp = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": self.api_key,
                "anthropic-version": "2023-06-01",
            },
            json=payload,
            timeout=60.0,
        )
        resp.raise_for_status()
        text = resp.json()["content"][0]["text"]
        return json.loads(text)
