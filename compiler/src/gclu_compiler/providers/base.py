from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, Type, TypeVar
from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMProvider(ABC):
    """Unified structured-output interface for BYO LLM providers."""

    provider_name: str

    def __init__(self, model: str, temperature: float = 0.1) -> None:
        self.model = model
        self.temperature = temperature

    @abstractmethod
    def complete_json(self, system_prompt: str, user_prompt: str, schema: Dict[str, Any]) -> Dict[str, Any]:
        """Return a JSON object conforming to `schema`."""

    def complete_model(self, system_prompt: str, user_prompt: str, model_cls: Type[T]) -> T:
        data = self.complete_json(system_prompt, user_prompt, model_cls.model_json_schema())
        return model_cls.model_validate(data)
