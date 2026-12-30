from abc import ABC, abstractmethod
import asyncio
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel


@dataclass(slots=True)
class LLMResponse:
    """Provider-agnostic response metadata and content from an LLM call."""

    text: str
    provider: str
    model_name: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    parsed: Any = None


class BaseLLMProvider(ABC):
    """Abstract interface for LLM text, structured output, and embedding providers."""

    @abstractmethod
    async def generate_text(
        self,
        prompt: str,
        system_instruction: str | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        """Generate free-form text from a prompt."""

    @abstractmethod
    async def generate_structured(
        self,
        prompt: str,
        response_schema: type[BaseModel],
        system_instruction: str | None = None,
        temperature: float = 0.1,
    ) -> LLMResponse:
        """Generate structured JSON validated against a Pydantic schema."""

    @abstractmethod
    async def embed_text(self, text: str) -> list[float]:
        """Generate a 768-dimensional embedding vector for the input text."""

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Generate 768-dimensional embeddings for a batch of texts."""
        if not texts:
            return []
        semaphore = asyncio.Semaphore(4)

        async def _embed_one(item: str) -> list[float]:
            async with semaphore:
                return await self.embed_text(item)

        return list(await asyncio.gather(*(_embed_one(t) for t in texts)))


LLMProvider = BaseLLMProvider
