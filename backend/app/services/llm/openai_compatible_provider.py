import time
from typing import Any

import httpx
from pydantic import BaseModel

from app.core.config import settings
from app.services.llm.base import BaseLLMProvider, LLMResponse


class OpenAICompatibleProvider(BaseLLMProvider):
    """Provider-independent adapter for any OpenAI-compatible chat/embeddings endpoint."""

    provider_name = "openai_compatible"

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model_name: str | None = None,
        embedding_model: str | None = None,
    ) -> None:
        self._api_key = (
            settings.OPENAI_COMPATIBLE_API_KEY if api_key is None else api_key
        ).strip()
        self._base_url = (
            settings.OPENAI_COMPATIBLE_BASE_URL if base_url is None else base_url
        ).rstrip("/")
        self._model_name = model_name or settings.OPENAI_COMPATIBLE_MODEL
        self._embedding_model = embedding_model or settings.OPENAI_COMPATIBLE_EMBEDDING_MODEL

    def _headers(self) -> dict[str, str]:
        if not self._api_key:
            raise RuntimeError("OPENAI_COMPATIBLE_API_KEY is not configured.")
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    async def generate_text(
        self,
        prompt: str,
        system_instruction: str | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        messages: list[dict[str, str]] = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        messages.append({"role": "user", "content": prompt})

        start = time.perf_counter()
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{self._base_url}/chat/completions",
                headers=self._headers(),
                json={
                    "model": self._model_name,
                    "messages": messages,
                    "temperature": temperature,
                },
            )
            resp.raise_for_status()
            payload = resp.json()
        latency_ms = int((time.perf_counter() - start) * 1000)

        choice = (payload.get("choices") or [{}])[0]
        text = str((choice.get("message") or {}).get("content") or "")
        usage = payload.get("usage") or {}
        return LLMResponse(
            text=text,
            provider=self.provider_name,
            model_name=self._model_name,
            input_tokens=int(usage.get("prompt_tokens") or 0),
            output_tokens=int(usage.get("completion_tokens") or 0),
            latency_ms=latency_ms,
        )

    async def generate_structured(
        self,
        prompt: str,
        response_schema: type[BaseModel],
        system_instruction: str | None = None,
        temperature: float = 0.1,
    ) -> LLMResponse:
        schema_hint = response_schema.model_json_schema()
        sys_msg = (
            f"{system_instruction or ''}\n"
            f"Respond ONLY with valid JSON conforming to this JSON schema: {schema_hint}"
        ).strip()
        resp = await self.generate_text(
            prompt=prompt,
            system_instruction=sys_msg,
            temperature=temperature,
        )
        validated = response_schema.model_validate_json(resp.text)
        resp.parsed = validated
        return resp

    async def embed_text(self, text: str) -> list[float]:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                f"{self._base_url}/embeddings",
                headers=self._headers(),
                json={"model": self._embedding_model, "input": text},
            )
            resp.raise_for_status()
            payload: dict[str, Any] = resp.json()
        data = payload.get("data") or []
        if not data:
            raise RuntimeError("Embedding endpoint returned no vectors.")
        return list(data[0]["embedding"])
