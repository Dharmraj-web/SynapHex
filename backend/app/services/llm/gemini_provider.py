import asyncio
import time
from typing import Any

from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, ValidationError
from tenacity import (
    AsyncRetrying,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential,
)

from app.core.cache import TTLCache
from app.core.config import settings
from app.services.llm.base import BaseLLMProvider, LLMResponse

_EMBEDDING_CACHE: TTLCache[list[float]] = TTLCache(max_entries=512, ttl_seconds=900.0)


def _is_transient_gemini_error(exc: BaseException) -> bool:
    """Return True for transient network, timeout, or rate-limit errors."""
    if isinstance(exc, (ValidationError, ValueError)):
        return False
    if isinstance(exc, RuntimeError) and "GEMINI_API_KEY" in str(exc):
        return False
    if isinstance(exc, (TimeoutError, ConnectionError, OSError)):
        return True
    if isinstance(exc, genai_errors.APIError):
        status_code = getattr(exc, "code", None)
        return status_code in {408, 429, 500, 502, 503, 504}
    return False


def _extract_token_usage(response: Any) -> tuple[int, int]:
    """Safely extract (input_tokens, output_tokens) from Gemini usage_metadata."""
    metadata = getattr(response, "usage_metadata", None)
    if metadata is None:
        return 0, 0
    input_tokens = getattr(metadata, "prompt_token_count", 0) or 0
    output_tokens = getattr(metadata, "candidates_token_count", 0) or 0
    return int(input_tokens), int(output_tokens)


class GeminiProvider(BaseLLMProvider):
    """Google Gemini LLM and embedding client using the google-genai SDK."""

    provider_name = "google"

    def __init__(
        self,
        api_key: str | None = None,
        model_name: str | None = None,
        embedding_model: str | None = None,
        max_concurrency: int | None = None,
    ) -> None:
        self._api_key = (
            settings.GEMINI_API_KEY if api_key is None else api_key
        ).strip()
        self._model_name = model_name or settings.GEMINI_MODEL
        self._embedding_model = (
            embedding_model or settings.GEMINI_EMBEDDING_MODEL
        )
        self._max_concurrency = max(
            1,
            max_concurrency or settings.LLM_MAX_CONCURRENCY,
        )
        self._client: genai.Client | None = None
        self._semaphores: dict[int, asyncio.Semaphore] = {}

    def _get_client(self) -> genai.Client:
        if not self._api_key:
            raise RuntimeError(
                "GEMINI_API_KEY is not configured in backend/.env"
            )
        if self._client is None:
            self._client = genai.Client(api_key=self._api_key)
        return self._client

    def _get_semaphore(self) -> asyncio.Semaphore:
        loop_id = id(asyncio.get_running_loop())
        semaphore = self._semaphores.get(loop_id)
        if semaphore is None:
            semaphore = asyncio.Semaphore(self._max_concurrency)
            self._semaphores[loop_id] = semaphore
        return semaphore

    async def _run_with_retry(self, fn: Any, *args: Any, **kwargs: Any) -> Any:
        semaphore = self._get_semaphore()
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(3),
            wait=wait_exponential(multiplier=1, min=1, max=8),
            retry=retry_if_exception(_is_transient_gemini_error),
            reraise=True,
        ):
            with attempt:
                async with semaphore:
                    return await asyncio.to_thread(fn, *args, **kwargs)

    async def generate_text(
        self,
        prompt: str,
        system_instruction: str | None = None,
        temperature: float = 0.2,
    ) -> LLMResponse:
        client = self._get_client()
        config = types.GenerateContentConfig(
            temperature=temperature,
            system_instruction=system_instruction,
        )

        start = time.perf_counter()
        response = await self._run_with_retry(
            client.models.generate_content,
            model=self._model_name,
            contents=prompt,
            config=config,
        )
        latency_ms = int((time.perf_counter() - start) * 1000)

        input_tokens, output_tokens = _extract_token_usage(response)
        text = getattr(response, "text", None) or ""
        return LLMResponse(
            text=text,
            provider=self.provider_name,
            model_name=self._model_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
        )

    async def generate_structured(
        self,
        prompt: str,
        response_schema: type[BaseModel],
        system_instruction: str | None = None,
        temperature: float = 0.1,
    ) -> LLMResponse:
        client = self._get_client()
        config = types.GenerateContentConfig(
            temperature=temperature,
            system_instruction=system_instruction,
            response_mime_type="application/json",
            response_schema=response_schema,
        )

        start = time.perf_counter()
        response = await self._run_with_retry(
            client.models.generate_content,
            model=self._model_name,
            contents=prompt,
            config=config,
        )
        latency_ms = int((time.perf_counter() - start) * 1000)

        input_tokens, output_tokens = _extract_token_usage(response)
        raw_text = getattr(response, "text", None) or ""
        parsed_obj = getattr(response, "parsed", None)

        if isinstance(parsed_obj, response_schema):
            validated = parsed_obj
        elif parsed_obj is not None:
            validated = response_schema.model_validate(parsed_obj)
        else:
            validated = response_schema.model_validate_json(raw_text)

        return LLMResponse(
            text=raw_text or validated.model_dump_json(),
            provider=self.provider_name,
            model_name=self._model_name,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            latency_ms=latency_ms,
            parsed=validated,
        )

    async def embed_text(self, text: str) -> list[float]:
        cache_key = f"{self._embedding_model}:{text}"
        cached = _EMBEDDING_CACHE.get(cache_key)
        if cached is not None:
            return list(cached)

        client = self._get_client()
        config = types.EmbedContentConfig(output_dimensionality=768)

        result = await self._run_with_retry(
            client.models.embed_content,
            model=self._embedding_model,
            contents=text,
            config=config,
        )

        embeddings = getattr(result, "embeddings", None) or []
        if not embeddings:
            raise RuntimeError("Gemini embedding API returned no vectors.")
        vector = list(embeddings[0].values)
        _EMBEDDING_CACHE.set(cache_key, vector)
        return vector
