import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock
import uuid

from pydantic import BaseModel
import pytest

from app.models.research import UsageRecord
from app.services.llm import GeminiProvider, LLMResponse, record_usage


class SampleResearchPlan(BaseModel):
    topic: str
    sub_queries: list[str]


def test_gemini_provider_raises_when_api_key_missing() -> None:
    provider = GeminiProvider(api_key="")

    with pytest.raises(RuntimeError, match="GEMINI_API_KEY is not configured"):
        asyncio.run(provider.generate_text("Hello"))


def test_generate_structured_validates_pydantic_schema(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = GeminiProvider(api_key="unit-test-key", model_name="gemini-3.8-flash")

    fake_response = SimpleNamespace(
        text='{"topic": "Quantum Computing", "sub_queries": ["error correction", "hardware"]}',
        parsed=None,
        usage_metadata=SimpleNamespace(
            prompt_token_count=42,
            candidates_token_count=19,
        ),
    )

    fake_models = SimpleNamespace(generate_content=MagicMock(return_value=fake_response))
    fake_client = SimpleNamespace(models=fake_models)
    monkeypatch.setattr(provider, "_get_client", lambda: fake_client)

    result = asyncio.run(
        provider.generate_structured(
            prompt="Create a plan",
            response_schema=SampleResearchPlan,
        )
    )

    assert isinstance(result, LLMResponse)
    assert isinstance(result.parsed, SampleResearchPlan)
    assert result.parsed.topic == "Quantum Computing"
    assert result.parsed.sub_queries == ["error correction", "hardware"]
    assert result.input_tokens == 42
    assert result.output_tokens == 19
    assert result.provider == "google"
    assert result.model_name == "gemini-3.8-flash"
    assert result.latency_ms >= 0


def test_record_usage_persists_usage_record() -> None:
    mock_db = MagicMock()
    user_id = uuid.uuid4()
    project_id = uuid.uuid4()
    llm_resp = LLMResponse(
        text="Summary output",
        provider="google",
        model_name="gemini-3.8-flash",
        input_tokens=120,
        output_tokens=85,
        latency_ms=340,
    )

    record = record_usage(
        db=mock_db,
        user_id=user_id,
        llm_response=llm_resp,
        operation_type="planning",
        project_id=project_id,
    )

    assert isinstance(record, UsageRecord)
    assert record.user_id == user_id
    assert record.project_id == project_id
    assert record.provider == "google"
    assert record.model_name == "gemini-3.8-flash"
    assert record.operation_type == "planning"
    assert record.input_tokens == 120
    assert record.output_tokens == 85
    assert record.latency_ms == 340
    mock_db.add.assert_called_once_with(record)
    mock_db.commit.assert_called_once()
    mock_db.refresh.assert_called_once_with(record)
