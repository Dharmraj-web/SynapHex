import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
import uuid

from fastapi.testclient import TestClient
import pytest

from app.agents import writer as writer_module
from app.agents.state import ReportSectionsOutput, ResearchState
from app.api.deps import get_current_user
from app.core.database import get_db
from app.main import app
from app.services.llm.base import LLMResponse
from app.services.research.knowledge_graph import build_knowledge_graph


def test_knowledge_graph_builder_extracts_entities_claims_and_relations() -> None:
    graph = build_knowledge_graph(
        query="AI Compute in India 2030",
        sources=[
            {
                "id": "src-1",
                "url": "https://indiaai.gov.in/mission",
                "domain": "indiaai.gov.in",
                "title": "IndiaAI Mission",
                "credibility_score": 0.91,
                "source_category": "government",
            }
        ],
        claims=[
            {
                "claim_id": "c-1",
                "claim_text": "IndiaAI Mission deployed 18,400 GPUs.",
                "entity": "IndiaAI Mission",
                "verification_label": "verified",
                "supporting_source_ids": ["src-1"],
                "confidence_score": 0.92,
            }
        ],
        findings=[{"category": "infrastructure", "source_id": "src-1"}],
    )

    node_types = {n["type"] for n in graph["nodes"]}
    assert {"topic", "source", "claim", "entity", "category"} <= node_types
    relations = {e["relation"] for e in graph["edges"]}
    assert "HAS_CLAIM" in relations
    assert "SUPPORTED_BY" in relations


def test_compare_and_report_qa_endpoints(monkeypatch: pytest.MonkeyPatch) -> None:
    user_id = uuid.uuid4()
    p1_id = uuid.uuid4()
    p2_id = uuid.uuid4()
    fake_user = SimpleNamespace(id=user_id, email="user@synaphex.ai", is_active=True)

    proj1 = SimpleNamespace(id=p1_id, user_id=user_id, title="AI Compute 2030", query="AI Compute 2030")
    proj2 = SimpleNamespace(id=p2_id, user_id=user_id, title="Battery Economics", query="Battery Economics")
    rep1 = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=p1_id,
        version=1,
        executive_summary="Sovereign GPU clusters expand compute supply.",
        structured_sections={"findings": "18,400 GPUs deployed.", "_quality_evaluation": {"overall_score": 92.0, "quality_gate": "Publish"}},
        citations=[{"id": "src-1", "title": "IndiaAI", "url": "https://indiaai.gov.in", "domain": "indiaai.gov.in"}],
        created_at=datetime.now(timezone.utc),
    )
    rep2 = SimpleNamespace(
        id=uuid.uuid4(),
        project_id=p2_id,
        version=1,
        executive_summary="Solid-state batteries target higher energy density.",
        structured_sections={"findings": "22% higher density.", "_quality_evaluation": {"overall_score": 85.0, "quality_gate": "Publish with Limitations"}},
        citations=[{"id": "src-2", "title": "Battery Study", "url": "https://arxiv.org/abs/1", "domain": "arxiv.org"}],
        created_at=datetime.now(timezone.utc),
    )

    mock_db = MagicMock()
    mock_db.scalar.side_effect = [proj1, rep1, proj2, rep2, proj1, rep1]
    mock_db.scalars.return_value.all.return_value = []

    fake_provider = MagicMock()
    fake_provider.generate_text = AsyncMock(
        return_value=LLMResponse(
            text="The report notes 18,400 GPUs were deployed [1].",
            provider="google",
            model_name="gemini-3.8-flash",
            input_tokens=50,
            output_tokens=20,
            latency_ms=40,
        )
    )
    monkeypatch.setattr("app.api.v1.projects.get_llm_provider", lambda: fake_provider)
    monkeypatch.setattr("app.api.v1.projects.record_usage", MagicMock())

    app.dependency_overrides[get_current_user] = lambda: fake_user
    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        cmp_resp = client.get(f"/api/v1/projects/compare?ids={p1_id},{p2_id}")
        assert cmp_resp.status_code == 200
        cmp_body = cmp_resp.json()
        assert len(cmp_body["reports"]) == 2
        assert len(cmp_body["divergences"]) >= 1

        qa_resp = client.post(
            f"/api/v1/projects/{p1_id}/report/ask",
            json={"question": "How many GPUs were deployed?"},
        )
        assert qa_resp.status_code == 200
        assert "18,400 GPUs" in qa_resp.json()["answer"]
    finally:
        app.dependency_overrides.clear()


def test_multilanguage_hindi_directive_passed_to_writer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured_prompts: list[str] = []

    async def _fake_structured(prompt: str, **kwargs):
        captured_prompts.append(prompt)
        return LLMResponse(
            text="{}",
            provider="google",
            model_name="gemini-3.8-flash",
            input_tokens=30,
            output_tokens=30,
            latency_ms=50,
            parsed=ReportSectionsOutput(
                executive_summary="सारांश",
                introduction="परिचय",
                methodology="कार्यप्रणाली",
                findings="निष्कर्ष",
                data_analysis="डेटा विश्लेषण",
                opportunities="अवसर",
                challenges="चुनौतियाँ",
                conclusion="निष्कर्ष",
            ),
        )

    fake_provider = MagicMock()
    fake_provider.generate_structured = AsyncMock(side_effect=_fake_structured)
    monkeypatch.setattr(writer_module, "get_llm_provider", lambda: fake_provider)

    state: ResearchState = {
        "query": "AI in India",
        "language": "hi",
        "sources": [{"id": "s1", "title": "IndiaAI", "url": "https://indiaai.gov.in", "domain": "indiaai.gov.in", "status": "accepted"}],
        "verified_claims": [],
        "analysis": {},
    }
    updated = asyncio.run(writer_module.writer_node(state))
    assert updated["report"]["executive_summary"] == "सारांश"
    assert "Hindi (Devanagari script)" in captured_prompts[0]
