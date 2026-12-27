from __future__ import annotations

import json
import os
from typing import Any, Dict
import httpx
from .base import LLMProvider


class GeminiProvider(LLMProvider):
    provider_name = "gemini"

    def __init__(self, model: str = "gemini-2.5-flash", api_key: str | None = None, temperature: float = 0.1) -> None:
        super().__init__(model=model, temperature=temperature)
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY", "")

    def complete_json(self, system_prompt: str, user_prompt: str, schema: Dict[str, Any]) -> Dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is not set")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.api_key}"
        payload = {
            "system_instruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": self.temperature,
                "responseMimeType": "application/json",
            },
        }
        resp = httpx.post(url, json=payload, timeout=60.0)
        resp.raise_for_status()
        text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        return json.loads(text)
