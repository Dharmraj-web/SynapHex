from app.services.llm.base import BaseLLMProvider, LLMResponse
from app.services.llm.gemini_provider import GeminiProvider
from app.services.llm.usage_tracker import record_usage


def get_llm_provider() -> BaseLLMProvider:
    """Return the configured default LLM provider instance."""
    return GeminiProvider()


__all__ = [
    "BaseLLMProvider",
    "LLMResponse",
    "GeminiProvider",
    "get_llm_provider",
    "record_usage",
]
