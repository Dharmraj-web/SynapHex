import asyncio
from unittest.mock import AsyncMock, MagicMock
import uuid

import pytest

from app.agents import analyst as analyst_module
from app.agents import planner as planner_module
from app.agents import researcher as researcher_module
from app.agents.state import (
    AnalystOutput,
    FindingItem,
    PlannerOutput,
    ResearchState,
    ResearcherOutput,
    SubTaskPlan,
)
from app.services.llm.base import LLMResponse
from app.services.research import SearchResultItem


def test_planner_node_populates_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    plan_output = PlannerOutput(
        sub_tasks=[
            SubTaskPlan(
                sub_question="What is the GPU compute roadmap?",
                search_query="India AI compute mission GPU roadmap 2030",
                agent_focus="technology",
            ),
            SubTaskPlan(
                sub_question="What policies govern AI deployment?",
                search_query="India AI regulation policy framework",
                agent_focus="policy",
            ),
            SubTaskPlan(
                sub_question="How is enterprise adoption evolving?",
                search_query="Enterprise AI adoption India market forecast",
                agent_focus="market",
            ),
        ]
    )

    fake_provider = MagicMock()
    fake_provider.generate_structured = AsyncMock(
        return_value=LLMResponse(
            text="{}",
            provider="google",
            model_name="gemini-3.8-flash",
            input_tokens=50,
            output_tokens=75,
            latency_ms=120,
            parsed=plan_output,
        )
    )

    monkeypatch.setattr(planner_module, "get_llm_provider", lambda: fake_provider)
    monkeypatch.setattr(planner_module, "update_project_status", MagicMock())
    monkeypatch.setattr(
        planner_module,
        "save_research_tasks",
        MagicMock(return_value=[str(uuid.uuid4()) for _ in range(3)]),
    )
    monkeypatch.setattr(planner_module, "log_agent_execution", MagicMock())
    monkeypatch.setattr(planner_module, "persist_llm_usage", MagicMock())

    initial_state: ResearchState = {
        "project_id": str(uuid.uuid4()),
        "user_id": str(uuid.uuid4()),
        "query": "Future of AI in India by 2030",
        "depth": "standard",
        "review_iteration": 0,
    }

    updated = asyncio.run(planner_module.planner_node(initial_state))
    assert len(updated["plan"]) == 3
    assert updated["plan"][0]["search_query"] == "India AI compute mission GPU roadmap 2030"
    assert "task_id" in updated["plan"][0]


def test_researcher_node_populates_sources_and_findings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_search_results = [
        SearchResultItem(
            title="IndiaAI Mission Overview",
            url="https://indiaai.gov.in/mission",
            normalized_url="https://indiaai.gov.in/mission",
            domain="indiaai.gov.in",
            snippet="National compute capacity expansion plan.",
        )
    ]

    fake_engine = MagicMock()
    fake_engine.search = AsyncMock(return_value=fake_search_results)

    researcher_output = ResearcherOutput(
        findings=[
            FindingItem(
                category="policy",
                finding_text="IndiaAI Mission targets 10,000+ GPUs for public research.",
                confidence_level="high",
                source_url="https://indiaai.gov.in/mission",
            )
        ]
    )

    fake_provider = MagicMock()
    fake_provider.generate_structured = AsyncMock(
        return_value=LLMResponse(
            text="{}",
            provider="google",
            model_name="gemini-3.8-flash",
            input_tokens=110,
            output_tokens=60,
            latency_ms=210,
            parsed=researcher_output,
        )
    )

    monkeypatch.setattr(researcher_module, "WebResearchEngine", lambda: fake_engine)
    monkeypatch.setattr(
        researcher_module,
        "fetch_and_extract_text",
        AsyncMock(return_value="<untrusted_web_content source=\"https://indiaai.gov.in/mission\">\nNational compute\n</untrusted_web_content>"),
    )
    monkeypatch.setattr(researcher_module, "get_llm_provider", lambda: fake_provider)
    monkeypatch.setattr(researcher_module, "update_project_status", MagicMock())
    monkeypatch.setattr(researcher_module, "save_sources_and_findings", MagicMock())
    monkeypatch.setattr(researcher_module, "log_agent_execution", MagicMock())
    monkeypatch.setattr(researcher_module, "persist_llm_usage", MagicMock())

    state: ResearchState = {
        "project_id": str(uuid.uuid4()),
        "user_id": str(uuid.uuid4()),
        "query": "Future of AI in India by 2030",
        "depth": "standard",
        "plan": [
            {
                "task_id": str(uuid.uuid4()),
                "sub_question": "What is the national AI compute roadmap?",
                "search_query": "IndiaAI Mission compute GPUs",
                "agent_focus": "policy",
            }
        ],
    }

    updated = asyncio.run(researcher_module.researcher_node(state))
    assert len(updated["sources"]) == 1
    assert updated["sources"][0]["domain"] == "indiaai.gov.in"
    assert len(updated["findings"]) == 1
    assert updated["findings"][0]["category"] == "policy"


def test_analyst_node_populates_analysis(monkeypatch: pytest.MonkeyPatch) -> None:
    analyst_output = AnalystOutput(
        key_trends=["Rapid expansion of sovereign GPU clusters"],
        data_analysis="Public-private compute capacity is scaling from pilot clusters toward 10k+ GPUs.",
        opportunities=["Localized Indic foundation models"],
        challenges=["Power grid and semiconductor supply constraints"],
    )

    fake_provider = MagicMock()
    fake_provider.generate_structured = AsyncMock(
        return_value=LLMResponse(
            text="{}",
            provider="google",
            model_name="gemini-3.8-flash",
            input_tokens=90,
            output_tokens=80,
            latency_ms=150,
            parsed=analyst_output,
        )
    )

    monkeypatch.setattr(analyst_module, "get_llm_provider", lambda: fake_provider)
    monkeypatch.setattr(analyst_module, "update_project_status", MagicMock())
    monkeypatch.setattr(analyst_module, "log_agent_execution", MagicMock())
    monkeypatch.setattr(analyst_module, "persist_llm_usage", MagicMock())

    state: ResearchState = {
        "project_id": str(uuid.uuid4()),
        "user_id": str(uuid.uuid4()),
        "query": "Future of AI in India by 2030",
        "findings": [
            {
                "category": "policy",
                "finding_text": "IndiaAI Mission targets 10,000+ GPUs.",
                "confidence_level": "high",
                "source_url": "https://indiaai.gov.in/mission",
            }
        ],
    }

    updated = asyncio.run(analyst_module.analyst_node(state))
    assert updated["analysis"]["key_trends"] == ["Rapid expansion of sovereign GPU clusters"]
    assert "10k+ GPUs" in updated["analysis"]["data_analysis"]
    assert len(updated["analysis"]["opportunities"]) == 1
    assert len(updated["analysis"]["challenges"]) == 1
