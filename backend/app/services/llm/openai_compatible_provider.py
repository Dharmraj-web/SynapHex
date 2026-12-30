import time
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import settings
from app.services.llm.base import BaseLLMProvider, LLMResponse
from app.services.llm.json_repair import parse_and_validate_json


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
        max_repair_attempts: int = 3,
    ) -> LLMResponse:
        schema_hint = response_schema.model_json_schema()
        sys_msg = (
            f"{system_instruction or ''}\n"
            f"Respond ONLY with valid JSON conforming to this JSON schema: {schema_hint}"
        ).strip()
        attempts = max(1, min(3, max_repair_attempts))
        current_prompt = prompt
        total_in = 0
        total_out = 0
        total_lat = 0
        last_exc: Exception | None = None

        for attempt in range(attempts):
            resp = await self.generate_text(
                prompt=current_prompt,
                system_instruction=sys_msg,
                temperature=temperature if attempt == 0 else 0.0,
            )
            total_in += resp.input_tokens
            total_out += resp.output_tokens
            total_lat += resp.latency_ms
            try:
                validated, _ = parse_and_validate_json(resp.text, response_schema)
                resp.parsed = validated
                resp.input_tokens = total_in
                resp.output_tokens = total_out
                resp.latency_ms = total_lat
                return resp
            except (ValidationError, ValueError) as exc:
                last_exc = exc
                if attempt + 1 < attempts:
                    current_prompt = (
                        f"{prompt}\n\n"
                        f"[SCHEMA REPAIR ATTEMPT {attempt + 1}] Previous output failed validation: {exc}. "
                        f"Return complete, valid JSON matching schema."
                    )

        assert last_exc is not None
        raise last_exc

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

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        async with httpx.AsyncClient(timeout=45.0) as client:
            resp = await client.post(
                f"{self._base_url}/embeddings",
                headers=self._headers(),
                json={"model": self._embedding_model, "input": texts},
            )
            resp.raise_for_status()
            payload: dict[str, Any] = resp.json()
        data = sorted(payload.get("data") or [], key=lambda item: item.get("index", 0))
        if len(data) != len(texts):
            raise RuntimeError("Batch embedding endpoint returned mismatched vector count.")
        return [list(item["embedding"]) for item in data]
