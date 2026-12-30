import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
import uuid

import httpx
import pytest

from app.agents import analyst as analyst_module
from app.agents import contradiction_detector as contradiction_module
from app.agents import fact_checker as fact_checker_module
from app.agents import graph as graph_module
from app.agents import planner as planner_module
from app.agents import researcher as researcher_module
from app.agents import reviewer as reviewer_module
from app.agents import writer as writer_module
from app.agents.state import (
    AgentAssignment,
    ClaimCheck,
    FactCheckerOutput,
    FindingItem,
    PlannerOutput,
    ResearchObjective,
    ResearchQuestion,
    ResearchState,
    ResearchSubtopic,
    ResearcherOutput,
)
from app.services.export import CitationValidator
from app.services.llm.base import LLMResponse
from app.services.llm.gemini_provider import GeminiProvider
from app.services.llm.json_repair import parse_and_validate_json
from app.services.research import (
    DiscoveredSource,
    SourceDiscoveryEngine,
    SourceRelevanceEngine,
    extract_core_question,
    sanitize_search_query,
)
from app.services.research.evidence import (
    CrossSourceVerifier,
    ExtractedClaim,
    classify_statement_type,
)

LONG_USER_PROMPT = (
    "Does AI actually increase software developer productivity, or does it create more work "
    "through debugging, code review, and maintenance?\n\n"
    "Conduct an in-depth research study using credible academic papers, industry reports, "
    "real-world experiments, and quantitative evidence.\n\n"
    "Requirements:\n"
    "1. Find at least 10 credible and relevant sources.\n"
    "2. Prioritize peer-reviewed research, official industry reports, and primary studies.\n"
    "3. Include real statistics, sample sizes, percentages, and measurable outcomes.\n"
    "4. Compare studies that show productivity improvements with studies showing productivity decreases.\n"
    "5. Verify important claims using independent sources.\n"
    "6. Identify contradictions, research limitations, and potential biases.\n"
    "7. Explain the impact on junior and senior developers separately.\n"
    "8. Evaluate long-term effects on software quality, debugging, maintenance, and technical debt.\n"
    "9. Provide citations for factual claims.\n"
    "10. Give a balanced conclusion supported by evidence.\n\n"
    "Do not invent statistics, citations, or research findings. Clearly identify insufficient evidence."
)


def test_query_utils_strips_instructions_and_bounds_search_queries() -> None:
    core = extract_core_question(LONG_USER_PROMPT)
    assert "Requirements:" not in core
    assert "Do not invent statistics" not in core
    assert "software developer productivity" in core

    sanitized = sanitize_search_query(LONG_USER_PROMPT, max_words=10)
    assert len(sanitized.split()) <= 10
    assert "\n" not in sanitized
    assert "Requirements" not in sanitized


def test_planner_synthesizes_subtasks_when_llm_leaves_sub_tasks_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Reproduce real Gemini failure where sub_tasks=[] but research_subtopics/assignments are populated
    llm_plan = PlannerOutput(
        sub_tasks=[],
        query_domain="software_engineering",
        research_objectives=[
            ResearchObjective(description="Measure developer speed gains vs debugging overhead.", priority=1),
            ResearchObjective(description="Compare junior vs senior developer outcomes.", priority=2),
            ResearchObjective(description="Evaluate technical debt and code review bottlenecks.", priority=3),
        ],
        research_questions=[
            ResearchQuestion(question="What do controlled trials show?", research_area="Empirical Benchmarks", priority=1),
            ResearchQuestion(question="How do junior vs senior engineers differ?", research_area="Developer Demographics", priority=2),
            ResearchQuestion(question="Does AI increase code churn and debugging overhead?", research_area="Limitations & Maintenance", priority=3),
        ],
        research_subtopics=[
            ResearchSubtopic(
                title="Empirical Benchmarks",
                research_area="Empirical Benchmarks",
                search_queries=["AI coding assistant randomized controlled trial productivity"],
                assigned_agent="academic_researcher",
                expected_evidence="Peer-reviewed RCT metrics and sample sizes.",
            ),
            ResearchSubtopic(
                title="Developer Demographics",
                research_area="Developer Demographics",
                search_queries=["junior senior developer AI productivity differences"],
                assigned_agent="domain_researcher",
                expected_evidence="Stratified productivity deltas by seniority.",
            ),
            ResearchSubtopic(
                title="Limitations & Maintenance",
                research_area="Limitations & Maintenance",
                search_queries=["AI generated code churn debugging code review overhead study"],
                assigned_agent="domain_researcher",
                expected_evidence="Code churn rates and review cycle time studies.",
            ),
        ],
        agent_assignments=[
            AgentAssignment(
                agent_name="academic_researcher",
                research_area="Empirical Benchmarks",
                subtopic="Controlled trials",
                search_queries=["AI coding assistant randomized controlled trial productivity"],
                expected_evidence="RCTs",
            )
        ],
    )

    fake_provider = MagicMock()
    fake_provider.generate_structured = AsyncMock(
        return_value=LLMResponse(
            text="{}",
            provider="google",
            model_name="gemini-3.5-flash-lite",
            input_tokens=120,
            output_tokens=200,
            latency_ms=90,
            parsed=llm_plan,
        )
    )
    monkeypatch.setattr(planner_module, "get_llm_provider", lambda: fake_provider)
    monkeypatch.setattr(planner_module, "update_project_status", MagicMock())
    monkeypatch.setattr(
        planner_module,
        "save_research_tasks",
        MagicMock(return_value=[str(uuid.uuid4()) for _ in range(5)]),
    )
    monkeypatch.setattr(planner_module, "log_agent_execution", MagicMock())
    monkeypatch.setattr(planner_module, "persist_llm_usage", MagicMock())

    out = asyncio.run(
        planner_module.planner_node(
            {
                "project_id": str(uuid.uuid4()),
                "user_id": str(uuid.uuid4()),
                "query": LONG_USER_PROMPT,
                "depth": "standard",
                "mode": "standard",
                "review_iteration": 0,
            }
        )
    )

    assert len(out["plan"]) >= 3
    for task in out["plan"]:
        assert task["research_objective"].strip()
        assert task["search_query"].strip()
        assert len(task["search_query"]) <= 120
        assert "Requirements:" not in task["search_query"]
        assert task["search_queries"]
        assert task["expected_evidence"].strip()
    assert out["agent_traces"][-1]["status"] == "completed"


def test_planner_fallback_on_invalid_json_generates_three_plus_crisp_subtasks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider = GeminiProvider(api_key="test-key", model_name="gemini-3.5-flash-lite")
    bad = SimpleNamespace(
        text="```json\n{broken: [}\n```",
        parsed=None,
        usage_metadata=SimpleNamespace(prompt_token_count=10, candidates_token_count=5),
    )
    repaired_obj = SimpleNamespace(
        text='{"sub_tasks": [{"sub_question": "What do RCTs show?", "research_objective": "Evaluate RCTs", "search_query": "AI coding RCT", "agent_focus": "scientific"}]}',
        parsed=None,
        usage_metadata=SimpleNamespace(prompt_token_count=15, candidates_token_count=20),
    )
    calls = {"n": 0}

    def _gen(*args, **kwargs):
        calls["n"] += 1
        return bad if calls["n"] == 1 else repaired_obj

    monkeypatch.setattr(
        provider,
        "_get_client",
        lambda: SimpleNamespace(models=SimpleNamespace(generate_content=_gen)),
    )
    recovered = asyncio.run(provider.generate_structured("Plan", PlannerOutput))
    assert isinstance(recovered.parsed, PlannerOutput)
    assert len(recovered.parsed.sub_tasks) == 1

    # Also test complete planner failure -> deterministic fallback with >= 3 crisp tasks
    failing_provider = MagicMock()
    failing_provider.generate_structured = AsyncMock(side_effect=RuntimeError("LLM outage"))
    monkeypatch.setattr(planner_module, "get_llm_provider", lambda: failing_provider)
    monkeypatch.setattr(planner_module, "update_project_status", MagicMock())
    monkeypatch.setattr(
        planner_module,
        "save_research_tasks",
        MagicMock(return_value=[str(uuid.uuid4()) for _ in range(4)]),
    )
    monkeypatch.setattr(planner_module, "log_agent_execution", MagicMock())
    monkeypatch.setattr(planner_module, "persist_llm_usage", MagicMock())

    out = asyncio.run(
        planner_module.planner_node(
            {
                "project_id": str(uuid.uuid4()),
                "user_id": str(uuid.uuid4()),
                "query": LONG_USER_PROMPT,
                "depth": "standard",
                "mode": "standard",
            }
        )
    )
    assert len(out["plan"]) >= 3
    for task in out["plan"]:
        assert "\n" not in task["search_query"]
        assert "Requirements:" not in task["search_query"]
        assert task["research_objective"]
        assert task["expected_evidence"]


def test_relevance_accepts_empirical_paper_for_multi_paragraph_prompt_and_dedups() -> None:
    engine = SourceRelevanceEngine(reference_date=datetime(2026, 12, 30, tzinfo=timezone.utc))
    sources = [
        DiscoveredSource(
            url="https://arxiv.org/abs/2302.06590?utm_source=feed",
            title="The Impact of AI on Developer Productivity: Evidence from GitHub Copilot",
            content=(
                "In a randomized controlled trial, developers using GitHub Copilot completed "
                "programming tasks 55.8% faster while code quality and debugging effort varied by task."
            ),
            source_category="academic",
            published_date="2023-02-13",
            author="Sida Peng et al.",
            publisher="arXiv",
            provider="arxiv",
        ),
        DiscoveredSource(
            url="https://arxiv.org/abs/2302.06590",
            title="The Impact of AI on Developer Productivity: Evidence from GitHub Copilot",
            content="Duplicate canonical URL for Peng et al.",
            source_category="academic",
            published_date="2023-02-13",
            provider="openalex",
        ),
        DiscoveredSource(
            url="https://www.merriam-webster.com/dictionary/productivity",
            title="Productivity Definition & Meaning",
            content="Definition of productivity.",
            source_category="web",
            provider="ddgs",
        ),
    ]
    res = engine.evaluate(sources, query=LONG_USER_PROMPT)
    assert len(res.accepted) == 1
    assert res.accepted[0].canonical_url == "https://arxiv.org/abs/2302.06590"
    assert len(res.rejected) == 2


def test_researcher_executes_multi_queries_and_records_search_api_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _failing_http(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "rate limit"})

    fake_web = MagicMock()
    fake_web.search = AsyncMock(return_value=[])
    fake_web.last_error = "DDGS rate limited"

    async def _discover_with_diag():
        async with httpx.AsyncClient(transport=httpx.MockTransport(_failing_http)) as client:
            eng = SourceDiscoveryEngine(
                web_engine=fake_web,
                http_client=client,
                max_retries=1,
                retry_backoff_seconds=0.0,
            )
            res = await eng.discover("AI developer productivity study", include_academic=True)
            return res, eng.last_diagnostics

    items, diag = asyncio.run(_discover_with_diag())
    assert items == []
    assert len(diag["provider_errors"]) >= 1

    # Verify researcher_node logs 'failed' (never 'completed') when 0 sources accepted
    fake_disc = MagicMock()
    fake_disc.discover = AsyncMock(return_value=[])
    fake_disc.last_diagnostics = {"provider_errors": ["HTTP 429 from semantic scholar"]}
    mock_log = MagicMock()
    mock_task_update = MagicMock()
    monkeypatch.setattr(researcher_module, "SourceDiscoveryEngine", lambda **kwargs: fake_disc)
    monkeypatch.setattr(researcher_module, "WebResearchEngine", lambda: fake_web)
    monkeypatch.setattr(researcher_module, "update_project_status", MagicMock())
    monkeypatch.setattr(researcher_module, "save_sources_and_findings", MagicMock())
    monkeypatch.setattr(researcher_module, "save_source_evaluations", MagicMock())
    monkeypatch.setattr(researcher_module, "update_research_task_statuses", mock_task_update)
    monkeypatch.setattr(researcher_module, "log_agent_execution", mock_log)

    tid = str(uuid.uuid4())
    out = asyncio.run(
        researcher_module.researcher_node(
            {
                "project_id": str(uuid.uuid4()),
                "user_id": "",
                "query": "AI developer productivity study",
                "plan": [
                    {
                        "task_id": tid,
                        "sub_question": "Q1",
                        "search_query": "AI developer productivity",
                        "search_queries": ["AI developer productivity", "GitHub Copilot RCT"],
                        "researcher_role": "academic_researcher",
                    }
                ],
            }
        )
    )
    assert fake_disc.discover.await_count >= 2
    assert out["sources"] == []
    assert any(t["agent_name"] == "Specialized Researchers" and t["status"] == "failed" for t in out["agent_traces"])
    assert any("0 credible sources" in err for err in out["errors"])
    mock_task_update.assert_called()


def test_claim_statement_types_and_citation_validation() -> None:
    assert classify_statement_type("Peng et al. reported 55.8% faster completion in 2023.") == "fact"
    assert classify_statement_type("AI coding speed suggests productivity depends on task complexity.") == "interpretation"
    assert classify_statement_type("AI agents are unlikely to replace engineering teams by 2030.") == "hypothesis"

    verifier = CrossSourceVerifier(reference_date=datetime(2026, 12, 30, tzinfo=timezone.utc))
    sources = [
        {
            "id": "src-1",
            "url": "https://arxiv.org/abs/2302.06590",
            "title": "Copilot Productivity RCT",
            "raw_content": "Peng et al. 2023 controlled experiment showed 55.8% faster HTTP server implementation.",
            "credibility_score": 0.9,
            "published_date": "2023-02-13",
            "source_category": "academic",
        }
    ]
    records = verifier.verify_claims(
        [
            ExtractedClaim(
                claim_text="Peng et al. 2023 controlled experiment showed 55.8% faster HTTP server implementation.",
                metric_value="55.8%",
                source_url="https://arxiv.org/abs/2302.06590",
                supporting_passage="55.8% faster HTTP server implementation.",
            ),
            ExtractedClaim(
                claim_text="Unrelated unsupported invention with zero evidence.",
                source_url="",
                supporting_passage="",
            ),
        ],
        sources,
    )
    assert records[0].statement_type == "fact"
    assert records[0].supporting_source_ids == ["src-1"]
    assert records[1].verification_label == "unsupported"

    cit_check = CitationValidator().validate(
        sections={"findings": "RCT showed speedup [1]. Fake [2]."},
        citations=[{"id": "src-1", "url": "https://arxiv.org/abs/2302.06590", "title": "Copilot RCT"}],
        accepted_sources=[{**sources[0], "status": "accepted"}],
    )
    assert cit_check.valid is False
    assert 2 in cit_check.out_of_range_markers


def test_complete_research_failure_blocks_hollow_report_and_marks_project_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_discovery = MagicMock()
    fake_discovery.discover = AsyncMock(return_value=[])
    fake_discovery.last_diagnostics = {"provider_errors": ["HTTP 429 Semantic Scholar", "DDGS 0 results"]}

    # If Writer were ever called during total failure, raise an AssertionError
    writer_mock = MagicMock(side_effect=AssertionError("Writer must NOT run on 0-source failure"))

    for mod in (
        planner_module,
        researcher_module,
        analyst_module,
        fact_checker_module,
        contradiction_module,
        reviewer_module,
    ):
        for attr in ("update_project_status", "log_agent_execution", "persist_llm_usage"):
            if hasattr(mod, attr):
                monkeypatch.setattr(mod, attr, MagicMock())

    monkeypatch.setattr(graph_module, "log_agent_execution", MagicMock())
    monkeypatch.setattr(graph_module, "update_project_status", MagicMock())
    monkeypatch.setattr(graph_module, "create_notification", MagicMock())
    monkeypatch.setattr(planner_module, "save_research_tasks", MagicMock(return_value=[str(uuid.uuid4()) for _ in range(4)]))
    monkeypatch.setattr(researcher_module, "SourceDiscoveryEngine", lambda **kwargs: fake_discovery)
    monkeypatch.setattr(researcher_module, "save_sources_and_findings", MagicMock())
    monkeypatch.setattr(researcher_module, "save_source_evaluations", MagicMock())
    monkeypatch.setattr(researcher_module, "update_research_task_statuses", MagicMock())
    monkeypatch.setattr(writer_module, "save_generated_report", writer_mock)

    # Planner fails LLM -> deterministic 4 crisp tracks; Researchers find 0 sources -> pre-writer gate fails cleanly
    failing_llm = MagicMock()
    failing_llm.generate_structured = AsyncMock(side_effect=RuntimeError("Offline"))
    monkeypatch.setattr(planner_module, "get_llm_provider", lambda: failing_llm)

    status_mock = MagicMock()
    notif_mock = MagicMock()
    monkeypatch.setattr(graph_module, "update_project_status", status_mock)
    monkeypatch.setattr(graph_module, "create_notification", notif_mock)

    final_state = asyncio.run(
        graph_module.run_research_pipeline(
            project_id=str(uuid.uuid4()),
            user_id=str(uuid.uuid4()),
            query=LONG_USER_PROMPT,
            config={"mode": "standard", "max_review_loops": 1},
        )
    )

    assert len(final_state["plan"]) >= 3
    assert final_state["sources"] == []
    assert final_state["report"] == {}
    assert final_state["quality_evaluation"]["quality_gate"] == "Research Execution Failed"
    assert final_state["quality_evaluation"]["hard_fail"] is True
    writer_mock.assert_not_called()

    # Final update_project_status must mark project "failed" with actionable error_message
    last_status_call = status_mock.call_args_list[-1]
    assert last_status_call.args[1] == "failed"
    assert "0 credible sources" in (last_status_call.kwargs.get("error_message") or "")
    notif_mock.assert_called_once()
    assert notif_mock.call_args.kwargs["type"] == "research_failed"
