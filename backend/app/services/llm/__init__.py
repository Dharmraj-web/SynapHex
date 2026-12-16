from app.core.config import settings
from app.services.llm.base import BaseLLMProvider, LLMProvider, LLMResponse
from app.services.llm.gemini_provider import GeminiProvider
from app.services.llm.openai_compatible_provider import OpenAICompatibleProvider
from app.services.llm.usage_tracker import record_usage


def get_llm_provider(provider_name: str | None = None) -> BaseLLMProvider:
    """Return the configured provider-independent LLMProvider instance."""
    selected = (provider_name or settings.LLM_PROVIDER or "google").strip().lower()
    if selected in {"openai", "openai_compatible", "compatible"}:
        return OpenAICompatibleProvider()
    return GeminiProvider()


__all__ = [
    "BaseLLMProvider",
    "LLMProvider",
    "LLMResponse",
    "GeminiProvider",
    "OpenAICompatibleProvider",
    "get_llm_provider",
    "record_usage",
]
