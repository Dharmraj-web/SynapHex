import asyncio
from unittest.mock import AsyncMock, MagicMock
import uuid

import pytest

from app.agents import contradiction_detector as contradiction_module
from app.agents import planner as planner_module
from app.agents import researcher as researcher_module
from app.agents.state import (
    ContradictionDetectorOutput,
    ContradictionItem,
    FindingItem,
    PlannerOutput,
    ResearchState,
    ResearcherOutput,
    SubTaskPlan,
)
from app.services.llm.base import LLMResponse
from app.services.research import DiscoveredSource


def test_dynamic_planner_assigns_tailored_researcher_roles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    plan_output = PlannerOutput(
        query_domain="science_policy",
        sub_tasks=[
            SubTaskPlan(
                sub_question="What do peer-reviewed studies say about solid-state battery energy density?",
                search_query="solid state battery energy density paper",
                agent_focus="scientific",
                researcher_role="academic_researcher",
                priority=1,
            ),
            SubTaskPlan(
                sub_question="What recent announcements were made by automakers in 2026?",
                search_query="solid state battery automaker news 2026",
                agent_focus="news",
                researcher_role="news_researcher",
                priority=2,
            ),
            SubTaskPlan(
                sub_question="What are the manufacturing cost dynamics?",
                search_query="solid state battery cost economics",
                agent_focus="economics",
                researcher_role="",  # Should infer domain_researcher
                priority=3,
            ),
        ],
    )

    fake_provider = MagicMock()
    fake_provider.generate_structured = AsyncMock(
        return_value=LLMResponse(
            text="{}",
            provider="google",
            model_name="gemini-3.8-flash",
            input_tokens=45,
            output_tokens=70,
            latency_ms=90,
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

    updated = asyncio.run(
        planner_module.planner_node(
            {
                "project_id": str(uuid.uuid4()),
                "user_id": str(uuid.uuid4()),
                "query": "Comparative economics of Solid-State batteries",
                "depth": "deep",
                "mode": "deep",
                "review_iteration": 0,
            }
        )
    )
    assert [t["researcher_role"] for t in updated["plan"]] == [
        "academic_researcher",
        "news_researcher",
        "domain_researcher",
    ]
    assert updated["agent_traces"][0]["agent_name"] == "Research Planner"
    assert updated["agent_traces"][0]["status"] == "completed"


def test_parallel_researchers_recover_from_single_worker_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _fake_discover(
        query: str,
        max_results_per_provider: int = 3,
        include_academic: bool | None = None,
        sub_question: str | None = None,
    ) -> list[DiscoveredSource]:
        if "failing" in query:
            raise RuntimeError("Upstream search timeout")
        return [
            DiscoveredSource(
                url="https://arxiv.org/abs/2605.00111",
                title="Solid-State Electrolyte Cost and Density Analysis",
                content=(
                    "Empirical analysis of solid-state battery manufacturing costs shows 22% higher "
                    "energy density in 2026 pilot lines."
                ),
                source_category="academic",
                published_date="2026-05-01",
                author="L. Wong",
                publisher="arXiv",
                provider="arxiv",
            )
        ]

    fake_discovery = MagicMock()
    fake_discovery.discover = AsyncMock(side_effect=_fake_discover)

    researcher_output = ResearcherOutput(
        findings=[
            FindingItem(
                category="economics",
                finding_text="Solid-state pilot lines achieved 22% higher energy density in 2026.",
                confidence_level="high",
                source_url="https://arxiv.org/abs/2605.00111",
            )
        ]
    )
    fake_provider = MagicMock()
    fake_provider.generate_structured = AsyncMock(
        return_value=LLMResponse(
            text="{}",
            provider="google",
            model_name="gemini-3.8-flash",
            input_tokens=80,
            output_tokens=40,
            latency_ms=100,
            parsed=researcher_output,
        )
    )

    monkeypatch.setattr(researcher_module, "SourceDiscoveryEngine", lambda **kwargs: fake_discovery)
    monkeypatch.setattr(researcher_module, "get_llm_provider", lambda: fake_provider)
    monkeypatch.setattr(researcher_module, "update_project_status", MagicMock())
    monkeypatch.setattr(researcher_module, "save_sources_and_findings", MagicMock())
    monkeypatch.setattr(researcher_module, "save_source_evaluations", MagicMock())
    monkeypatch.setattr(researcher_module, "log_agent_execution", MagicMock())
    monkeypatch.setattr(researcher_module, "persist_llm_usage", MagicMock())

    state: ResearchState = {
        "project_id": str(uuid.uuid4()),
        "user_id": str(uuid.uuid4()),
        "query": "Solid-state battery economics 2026",
        "depth": "deep",
        "plan": [
            {
                "task_id": str(uuid.uuid4()),
                "sub_question": "What is the solid-state battery density?",
                "search_query": "solid state battery density 2026",
                "researcher_role": "academic_researcher",
            },
            {
                "task_id": str(uuid.uuid4()),
                "sub_question": "What news exists?",
                "search_query": "failing news query",
                "researcher_role": "news_researcher",
            },
        ],
    }

    updated = asyncio.run(researcher_module.researcher_node(state))
    assert len(updated["sources"]) == 1
    assert len(updated["findings"]) == 1
    assert any("News Researcher" in lim for lim in updated["limitations"])
    trace_names = {t["agent_name"] for t in updated["agent_traces"]}
    assert {"Academic Researcher", "News Researcher", "Source Evaluator", "Specialized Researchers"} <= trace_names


def test_contradiction_detector_preserves_both_sides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cd_output = ContradictionDetectorOutput(
        contradictions=[
            ContradictionItem(
                topic="2026 Solid-State Commercialization Timeline",
                claim_a="Mass-market solid-state EVs launch in late 2026.",
                source_a_url="https://automaker.example.com/press",
                claim_b="Independent supply-chain analysts project volume production no earlier than 2028.",
                source_b_url="https://research.example.org/battery-outlook",
                conflict_reason="scope_and_definition",
                analysis="OEM press release refers to limited pilot trims whereas analysts measure >100k unit mass volume.",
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
            output_tokens=55,
            latency_ms=85,
            parsed=cd_output,
        )
    )
    monkeypatch.setattr(contradiction_module, "get_llm_provider", lambda: fake_provider)
    monkeypatch.setattr(contradiction_module, "update_project_status", MagicMock())
    monkeypatch.setattr(contradiction_module, "log_agent_execution", MagicMock())
    monkeypatch.setattr(contradiction_module, "persist_llm_usage", MagicMock())

    updated = asyncio.run(
        contradiction_module.contradiction_detector_node(
            {
                "project_id": str(uuid.uuid4()),
                "user_id": str(uuid.uuid4()),
                "query": "Solid-state EV timeline",
                "verified_claims": [{"claim_text": "Pilot launch in 2026", "verdict": "supported"}],
                "findings": [],
                "sources": [],
            }
        )
    )
    assert len(updated["contradictions"]) == 1
    assert updated["contradictions"][0]["conflict_reason"] == "scope_and_definition"
    assert updated["agent_traces"][-1]["agent_name"] == "Contradiction Detector"
