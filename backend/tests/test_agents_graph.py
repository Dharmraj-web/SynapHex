import asyncio
from unittest.mock import AsyncMock, MagicMock
import uuid

import pytest

from app.agents import analyst as analyst_module
from app.agents import contradiction_detector as contradiction_module
from app.agents import fact_checker as fact_checker_module
from app.agents import graph as graph_module
from app.agents import planner as planner_module
from app.agents import quality_evaluator as quality_evaluator_module
from app.agents import researcher as researcher_module
from app.agents import reviewer as reviewer_module
from app.agents import writer as writer_module
from app.agents.state import (
    AnalystOutput,
    ClaimCheck,
    ContradictionDetectorOutput,
    FactCheckerOutput,
    FindingItem,
    PlannerOutput,
    ReportSectionsOutput,
    ResearchState,
    ResearcherOutput,
    ReviewerOutput,
    SubTaskPlan,
)
from app.services.llm.base import LLMResponse
from app.services.research import SearchResultItem


def test_should_revise_routing() -> None:
    assert (
        graph_module.should_revise(
            {
                "review": {"approved": False},
                "review_iteration": 1,
                "max_review_loops": 2,
            }
        )
        == "revise"
    )
    assert (
        graph_module.should_revise(
            {
                "review": {"approved": False},
                "review_iteration": 2,
                "max_review_loops": 2,
            }
        )
        == "write"
    )
    assert (
        graph_module.should_revise(
            {
                "review": {"approved": True},
                "review_iteration": 1,
                "max_review_loops": 2,
            }
        )
        == "write"
    )


def test_full_research_graph_end_to_end(monkeypatch: pytest.MonkeyPatch) -> None:
    plan_output = PlannerOutput(
        sub_tasks=[
            SubTaskPlan(
                sub_question="How is AI compute scaling?",
                search_query="India AI compute capacity 2030",
                agent_focus="technology",
            )
        ]
    )
    researcher_output = ResearcherOutput(
        findings=[
            FindingItem(
                category="infrastructure",
                finding_text="Public GPU clusters are expanding under national initiatives.",
                confidence_level="high",
                source_url="https://indiaai.gov.in/mission",
            )
        ]
    )
    analyst_output = AnalystOutput(
        key_trends=["Sovereign compute expansion"],
        data_analysis="Capacity targets prioritize domestic inference and training.",
        opportunities=["Regional language models"],
        challenges=["Power and cooling density"],
    )
    fact_checker_output = FactCheckerOutput(
        verified_claims=[
            ClaimCheck(
                claim_text="Public GPU clusters are expanding under national initiatives.",
                verdict="supported",
                confidence_score=0.92,
                supporting_url="https://indiaai.gov.in/mission",
                notes="Directly backed by official mission overview.",
            )
        ]
    )
    reviewer_output = ReviewerOutput(
        approved=True,
        quality_score=0.9,
        gaps=[],
        revision_instructions="",
    )
    writer_output = ReportSectionsOutput(
        executive_summary="National AI compute is expanding steadily toward 2030.",
        introduction="This report examines AI infrastructure trajectories.",
        methodology="Multi-agent search, extraction, verification, and review.",
        findings="Public GPU pools are scaling rapidly.",
        data_analysis="Capacity investments align with regional model demands.",
        opportunities="Indic foundation models and enterprise automation.",
        challenges="Grid readiness and hardware supply.",
        conclusion="Sustained compute and talent investments underpin 2030 goals.",
    )

    def _make_provider(parsed_obj):
        prov = MagicMock()
        prov.generate_structured = AsyncMock(
            return_value=LLMResponse(
                text="{}",
                provider="google",
                model_name="gemini-3.8-flash",
                input_tokens=40,
                output_tokens=50,
                latency_ms=100,
                parsed=parsed_obj,
            )
        )
        return prov

    monkeypatch.setattr(planner_module, "get_llm_provider", lambda: _make_provider(plan_output))
    monkeypatch.setattr(researcher_module, "get_llm_provider", lambda: _make_provider(researcher_output))
    monkeypatch.setattr(analyst_module, "get_llm_provider", lambda: _make_provider(analyst_output))
    monkeypatch.setattr(fact_checker_module, "get_llm_provider", lambda: _make_provider(fact_checker_output))
    monkeypatch.setattr(contradiction_module, "get_llm_provider", lambda: _make_provider(ContradictionDetectorOutput(contradictions=[])))
    monkeypatch.setattr(reviewer_module, "get_llm_provider", lambda: _make_provider(reviewer_output))
    monkeypatch.setattr(writer_module, "get_llm_provider", lambda: _make_provider(writer_output))

    fake_engine = MagicMock()
    fake_engine.search = AsyncMock(
        return_value=[
            SearchResultItem(
                title="IndiaAI Mission",
                url="https://indiaai.gov.in/mission",
                normalized_url="https://indiaai.gov.in/mission",
                domain="indiaai.gov.in",
                snippet="National compute capacity expansion plan.",
            )
        ]
    )
    monkeypatch.setattr(researcher_module, "WebResearchEngine", lambda: fake_engine)
    monkeypatch.setattr(
        researcher_module,
        "fetch_and_extract_text",
        AsyncMock(return_value="<untrusted_web_content source=\"https://indiaai.gov.in/mission\">\nMission details\n</untrusted_web_content>"),
    )

    for mod in (
        planner_module,
        researcher_module,
        analyst_module,
        fact_checker_module,
        contradiction_module,
        reviewer_module,
        writer_module,
        quality_evaluator_module,
    ):
        if hasattr(mod, "update_project_status"):
            monkeypatch.setattr(mod, "update_project_status", MagicMock())
        if hasattr(mod, "log_agent_execution"):
            monkeypatch.setattr(mod, "log_agent_execution", MagicMock())
        if hasattr(mod, "persist_llm_usage"):
            monkeypatch.setattr(mod, "persist_llm_usage", MagicMock())
        if hasattr(mod, "update_report_quality_evaluation"):
            monkeypatch.setattr(mod, "update_report_quality_evaluation", MagicMock())

    monkeypatch.setattr(
        planner_module,
        "save_research_tasks",
        MagicMock(return_value=[str(uuid.uuid4())]),
    )
    monkeypatch.setattr(researcher_module, "save_sources_and_findings", MagicMock())
    monkeypatch.setattr(fact_checker_module, "save_verified_claims", MagicMock())
    monkeypatch.setattr(
        writer_module,
        "save_generated_report",
        MagicMock(
            return_value={
                "id": str(uuid.uuid4()),
                "project_id": "proj-1",
                "title": "Future of AI in India",
                "version": 1,
                "executive_summary": writer_output.executive_summary,
                "structured_sections": {
                    "introduction": writer_output.introduction,
                    "methodology": writer_output.methodology,
                    "findings": writer_output.findings,
                    "data_analysis": writer_output.data_analysis,
                    "opportunities": writer_output.opportunities,
                    "challenges": writer_output.challenges,
                    "conclusion": writer_output.conclusion,
                },
                "citations": [
                    {
                        "id": "src-1",
                        "title": "IndiaAI Mission",
                        "url": "https://indiaai.gov.in/mission",
                        "domain": "indiaai.gov.in",
                    }
                ],
                "created_at": "2026-12-06T00:00:00+00:00",
            }
        ),
    )

    compiled = graph_module.build_research_graph()
    initial_state: ResearchState = {
        "project_id": str(uuid.uuid4()),
        "user_id": str(uuid.uuid4()),
        "query": "Future of AI in India by 2030",
        "depth": "standard",
        "max_review_loops": 1,
        "review_iteration": 0,
        "plan": [],
        "sources": [],
        "findings": [],
        "analysis": {},
        "verified_claims": [],
        "review": {},
        "report": {},
        "events": [],
        "errors": [],
    }

    final_state = asyncio.run(compiled.ainvoke(initial_state))
    assert final_state["report"]["version"] == 1
    assert final_state["report"]["executive_summary"] == writer_output.executive_summary
    assert len(final_state["report"]["citations"]) == 1
    assert len(final_state["verified_claims"]) == 1
    assert final_state["review"]["approved"] is True
