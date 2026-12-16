import asyncio
from unittest.mock import AsyncMock, MagicMock
import uuid

import pytest

from app.agents import researcher as researcher_module
from app.agents.quality_evaluator import QualityEvaluatorAgent
from app.agents.state import FindingItem, ResearchState, ResearcherOutput
from app.services.export import CitationValidator
from app.services.llm.base import LLMResponse
from app.services.rag import pipeline as rag_pipeline
from app.services.research import DiscoveredSource


def test_retrieve_user_document_sources_enforces_user_isolation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user_id = str(uuid.uuid4())
    doc_id = uuid.uuid4()

    fake_provider = MagicMock()
    fake_provider.embed_text = AsyncMock(return_value=[0.02] * 768)
    monkeypatch.setattr(rag_pipeline, "get_llm_provider", lambda: fake_provider)

    fake_chunk = MagicMock(chunk_index=0, content="Internal Q3 compute cost fell by 18%.")
    fake_doc = MagicMock(id=doc_id, filename="internal_compute_memo.pdf")

    mock_db = MagicMock()
    mock_db.execute.return_value.all.return_value = [(fake_chunk, fake_doc)]
    monkeypatch.setattr(rag_pipeline, "_open_session", lambda: mock_db)

    results = asyncio.run(
        rag_pipeline.retrieve_user_document_sources(user_id=user_id, query="compute cost")
    )
    assert len(results) == 1
    assert results[0]["url"] == f"doc://{doc_id}"
    assert results[0]["source_type"] == "document"
    assert results[0]["provider"] == "private_rag"
    assert "Internal Q3 compute cost" in results[0]["raw_content"]


def test_hybrid_research_mode_merges_web_and_private_doc_citations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    web_source = DiscoveredSource(
        url="https://indiaai.gov.in/mission",
        title="IndiaAI Mission Compute Report",
        content="IndiaAI Mission targets 18,400 GPUs in 2026.",
        source_category="government",
        published_date="2026-06-01",
        provider="tavily",
    )
    fake_discovery = MagicMock()
    fake_discovery.discover = AsyncMock(return_value=[web_source])

    doc_url = f"doc://{uuid.uuid4()}"
    fake_rag_sources = [
        {
            "url": doc_url,
            "canonical_url": doc_url,
            "normalized_url": doc_url,
            "title": "Private Document: internal_gpu_audit.docx",
            "domain": "internal_document",
            "snippet": "Internal GPU utilization reached 84% across pilot workloads.",
            "content": "Internal GPU utilization reached 84% across pilot workloads.",
            "raw_content": "<untrusted_web_content source=\"doc://1\">Internal GPU utilization reached 84%.</untrusted_web_content>",
            "source_type": "document",
            "source_category": "research",
            "provider": "private_rag",
            "status": "accepted",
            "relevance_score": 0.9,
            "credibility_score": 0.9,
            "decision_reason": "Accepted private RAG document.",
        }
    ]

    researcher_output = ResearcherOutput(
        findings=[
            FindingItem(
                category="infrastructure",
                finding_text="Internal GPU utilization reached 84% alongside 18,400 national GPUs.",
                confidence_level="high",
                source_url=doc_url,
            )
        ]
    )
    fake_provider = MagicMock()
    fake_provider.generate_structured = AsyncMock(
        return_value=LLMResponse(
            text="{}",
            provider="google",
            model_name="gemini-3.8-flash",
            input_tokens=60,
            output_tokens=40,
            latency_ms=80,
            parsed=researcher_output,
        )
    )

    monkeypatch.setattr(researcher_module, "SourceDiscoveryEngine", lambda **kwargs: fake_discovery)
    monkeypatch.setattr(
        researcher_module,
        "retrieve_user_document_sources",
        AsyncMock(return_value=fake_rag_sources),
    )
    monkeypatch.setattr(researcher_module, "get_llm_provider", lambda: fake_provider)
    monkeypatch.setattr(researcher_module, "update_project_status", MagicMock())
    monkeypatch.setattr(researcher_module, "save_sources_and_findings", MagicMock())
    monkeypatch.setattr(researcher_module, "save_source_evaluations", MagicMock())
    monkeypatch.setattr(researcher_module, "log_agent_execution", MagicMock())
    monkeypatch.setattr(researcher_module, "persist_llm_usage", MagicMock())

    state: ResearchState = {
        "project_id": str(uuid.uuid4()),
        "user_id": str(uuid.uuid4()),
        "query": "IndiaAI Mission GPU compute utilization",
        "include_rag": True,
        "plan": [
            {
                "task_id": str(uuid.uuid4()),
                "sub_question": "What is GPU compute capacity?",
                "search_query": "IndiaAI Mission GPU compute",
                "researcher_role": "domain_researcher",
            }
        ],
    }

    updated = asyncio.run(researcher_module.researcher_node(state))
    source_types = {s["source_type"] for s in updated["sources"]}
    assert source_types == {"web", "document"}

    # Ensure CitationValidator & QualityEvaluator accept doc:// private document citations
    cit_check = CitationValidator().validate(
        sections={"findings": "Cited [1] and [2]."},
        citations=[
            {"id": "1", "title": "Web", "url": "https://indiaai.gov.in/mission", "domain": "indiaai.gov.in"},
            {"id": "2", "title": "Private", "url": doc_url, "domain": "internal_document"},
        ],
        accepted_sources=updated["sources"],
    )
    assert cit_check.valid is True
    assert len(cit_check.validated_citations) == 2

    q_res = QualityEvaluatorAgent().evaluate(
        report={
            "executive_summary": "Summary with private and public sources.",
            "structured_sections": {"methodology": "Hybrid RAG", "findings": "84% utilization."},
            "citations": cit_check.validated_citations,
        },
        sources=updated["sources"],
        verified_claims=[{"claim_text": "84% utilization", "verification_label": "verified"}],
        analysis={"key_trends": ["Hybrid"], "data_analysis": "Strong", "opportunities": ["O"], "challenges": ["C"]},
        contradictions=[],
        plan=[],
        review={"coverage_score": 0.9},
        agent_traces=[{"agent_name": "Planner", "status": "completed"}],
    )
    assert q_res.hard_fail is False
