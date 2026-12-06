from uuid import UUID

from sqlalchemy.orm import Session

from app.models.research import UsageRecord
from app.services.llm.base import LLMResponse


def record_usage(
    db: Session,
    user_id: UUID,
    llm_response: LLMResponse,
    operation_type: str,
    project_id: UUID | None = None,
) -> UsageRecord:
    """Persist an LLM token and latency metering record to PostgreSQL."""
    record = UsageRecord(
        user_id=user_id,
        project_id=project_id,
        provider=llm_response.provider,
        model_name=llm_response.model_name,
        operation_type=operation_type,
        input_tokens=max(0, llm_response.input_tokens),
        output_tokens=max(0, llm_response.output_tokens),
        latency_ms=max(0, llm_response.latency_ms),
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record
