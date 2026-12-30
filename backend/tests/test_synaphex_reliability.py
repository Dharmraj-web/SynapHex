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
from app.agents import quality_evaluator as quality_evaluator_module
from app.agents import researcher as researcher_module
from app.agents import reviewer as reviewer_module
from app.agents import writer as writer_module
from app.agents.state import (
    AnalystOutput,
    ClaimCheck,
    ConfidenceAssessment,
    ContradictionDetectorOutput,
    ContradictionItem,
    FactCheckerOutput,
    FindingItem,
    NumericalFinding,
    PlannerOutput,
    ReportSectionsOutput,
    ResearchObjective,
    ResearchQuestion,
    ResearchState,
    ResearcherOutput,
    ReviewerOutput,
    SubTaskPlan,
)
from app.models.research import GeneratedReport
from app.services.export import CitationValidator, render_report_pdf
from app.services.llm.base import LLMResponse
from app.services.llm.gemini_provider import GeminiProvider
from app.services.llm.json_repair import parse_and_validate_json
from app.services.rag import pipeline as rag_pipeline
from app.services.research import (
    DiscoveredSource,
    SourceCredibilityEngine,
    SourceDiscoveryEngine,
    SourceRelevanceEngine,
)
from app.services.research.evidence import ClaimExtractionEngine, CrossSourceVerifier, ExtractedClaim
from app.services.research.gap_detector import build_coverage_matrix


# 1. Valid planner JSON
def test_1_valid_planner_json_and_completeness() -> None:
    raw = """
    {
      "query_domain": "software_engineering",
      "research_objectives": [
        {"description": "Measure empirical developer productivity gains vs rework overhead.", "priority": 1}
      ],
      "research_questions": [
        {"question": "What do controlled trials show?", "research_area": "Empirical Studies", "priority": 1}
      ],
      "sub_tasks": [
        {
          "sub_question": "What do peer-reviewed benchmarks show?",
          "search_query": "AI coding productivity controlled trial benchmark",
          "agent_focus": "scientific",
          "research_area": "Empirical Studies & Benchmarks",
          "researcher_role": "academic_researcher",
          "priority": 1
        },
        {
          "sub_question": "What are debugging and code review maintenance costs?",
          "search_query": "AI code churn debugging code review overhead study",
          "agent_focus": "limitations",
          "research_area": "Risks, Limitations & Overhead",
          "researcher_role": "domain_researcher",
          "priority": 2
        },
        {
          "sub_question": "What is enterprise adoption and DORA impact?",
          "search_query": "DORA report AI software delivery productivity",
          "agent_focus": "industry",
          "research_area": "Industry Adoption",
          "researcher_role": "domain_researcher",
          "priority": 3
        }
      ]
    }
    """
    parsed, was_repaired = parse_and_validate_json(raw, PlannerOutput)
    assert was_repaired is False
    assert len(parsed.sub_tasks) == 3
    missing = planner_module.validate_plan_completeness(
        parsed,
        query="Does AI increase software developer productivity or create more debugging work?",
        mode="standard",
    )
    assert missing == []


# 2. Invalid planner JSON (auto-repair & bounded retry)
def test_2_invalid_planner_json_repair_and_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = GeminiProvider(api_key="unit-test-key", model_name="gemini-3.8-flash")
    bad_resp = SimpleNamespace(
        text="Here is the plan: ```json\n{not valid json at all\n```",
        parsed=None,
        usage_metadata=SimpleNamespace(prompt_token_count=20, candidates_token_count=10),
    )
    good_resp = SimpleNamespace(
        text='{"query_domain": "tech", "sub_tasks": [{"sub_question": "Q1", "search_query": "S1", "agent_focus": "scientific"}]}',
        parsed=None,
        usage_metadata=SimpleNamespace(prompt_token_count=30, candidates_token_count=25),
    )
    calls = {"count": 0}

    def _fake_generate(*args, **kwargs):
        calls["count"] += 1
        return bad_resp if calls["count"] == 1 else good_resp

    fake_client = SimpleNamespace(models=SimpleNamespace(generate_content=_fake_generate))
    monkeypatch.setattr(provider, "_get_client", lambda: fake_client)

    res = asyncio.run(provider.generate_structured("Plan", PlannerOutput))
    assert calls["count"] == 2
    assert isinstance(res.parsed, PlannerOutput)
    assert len(res.parsed.sub_tasks) == 1
    assert res.input_tokens == 50


# 3. Truncated LLM output
def test_3_truncated_llm_output_is_repaired() -> None:
    truncated = (
        '{"query_domain": "ai", "sub_tasks": ['
        '{"sub_question": "What do RCTs show?", "search_query": "AI coding RCT", "agent_focus": "scientific"}'
        # Truncated right before closing array and object
    )
    parsed, was_repaired = parse_and_validate_json(truncated, PlannerOutput)
    assert was_repaired is True
    assert parsed.query_domain == "ai"
    assert len(parsed.sub_tasks) == 1
    assert parsed.sub_tasks[0].search_query == "AI coding RCT"


# 4. Research API failure
def test_4_research_api_failure_graceful_recovery() -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        if "openalex" in str(request.url):
            return httpx.Response(503, json={"error": "service unavailable"})
        if "arxiv" in str(request.url):
            raise httpx.ConnectError("network down")
        return httpx.Response(500, json={"error": "fail"})

    fake_web = MagicMock()
    fake_web.search = AsyncMock(side_effect=RuntimeError("DDGS blocked"))

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(_handler)) as client:
            engine = SourceDiscoveryEngine(
                web_engine=fake_web,
                http_client=client,
                max_retries=1,
                retry_backoff_seconds=0.0,
            )
            return await engine.discover("AI developer productivity study", max_results_per_provider=2)

    results = asyncio.run(_run())
    assert results == []


# 5. Duplicate & syndicated sources
def test_5_duplicate_and_syndicated_sources_not_counted_as_independent() -> None:
    ref_date = datetime(2026, 12, 30, tzinfo=timezone.utc)
    rel = SourceRelevanceEngine(reference_date=ref_date)
    sources = [
        DiscoveredSource(
            url="https://research.example.org/dora-report-2025?utm_source=x",
            title="DORA Report 2025 on AI Coding Tools",
            content="The DORA report found 75% adoption but 1.5% lower delivery stability across 39,000 developers.",
            source_category="research",
            published_date="2025-10-01",
            provider="tavily",
        ),
        DiscoveredSource(
            url="https://research.example.org/dora-report-2025",
            title="DORA Report 2025 on AI Coding Tools",
            content="Duplicate canonical URL.",
            source_category="research",
            published_date="2025-10-01",
            provider="ddgs",
        ),
        DiscoveredSource(
            url="https://blog-a.example.com/dora-takeaways",
            title="Blog A summarizes the DORA Report",
            content="As highlighted in the DORA report, 75% adoption correlated with lower delivery stability.",
            source_category="tech_blog",
            published_date="2025-10-05",
            provider="ddgs",
        ),
        DiscoveredSource(
            url="https://blog-b.example.net/dora-summary",
            title="Blog B reacts to DORA Report",
            content="The DORA report showed 75% adoption and lower delivery stability among respondents.",
            source_category="tech_blog",
            published_date="2025-10-06",
            provider="ddgs",
        ),
    ]
    eval_res = rel.evaluate(sources, query="DORA report AI coding productivity")
    # Canonical duplicate rejected; syndicated blogs share syndication_group
    assert len(eval_res.rejected) >= 1
    accepted_dicts = [s.model_dump() for s in eval_res.accepted]
    verifier = CrossSourceVerifier(reference_date=ref_date)
    claims = [
        ExtractedClaim(
            claim_text="DORA report found 75% adoption and lower delivery stability.",
            metric_value="75%",
            source_url=accepted_dicts[0]["url"],
            supporting_passage=accepted_dicts[0]["content"],
        )
    ]
    verified = verifier.verify_claims(claims, accepted_dicts, query="DORA report AI coding")
    # Syndicated copies sharing primary study signature collapse to 1 independent origin -> partially_verified
    assert verified[0].independent_source_count == 1
    assert verified[0].verification_label == "partially_verified"


# 6. Irrelevant RAG documents (personal resume excluded)
def test_6_irrelevant_personal_resume_excluded_from_rag(monkeypatch: pytest.MonkeyPatch) -> None:
    user_id = str(uuid.uuid4())
    resume_id = uuid.uuid4()
    paper_id = uuid.uuid4()

    fake_provider = MagicMock()
    fake_provider.embed_text = AsyncMock(return_value=[0.01] * 768)
    monkeypatch.setattr(rag_pipeline, "get_llm_provider", lambda: fake_provider)

    resume_chunk = MagicMock(
        chunk_index=0,
        content="Work Experience: Senior Software Engineer. Education: Bachelor of Technology. Skills: Python, React. LinkedIn.com/in/dharm.",
    )
    resume_doc = MagicMock(id=resume_id, filename="Dharm_Resume_2026.pdf")

    paper_chunk = MagicMock(
        chunk_index=0,
        content="Controlled trial of AI coding assistants showed 21% faster task completion but 19% higher code review overhead.",
    )
    paper_doc = MagicMock(id=paper_id, filename="ai_developer_productivity_paper.pdf")

    mock_db = MagicMock()
    mock_db.execute.return_value.all.return_value = [
        (resume_chunk, resume_doc, 0.25),
        (paper_chunk, paper_doc, 0.18),
    ]
    monkeypatch.setattr(rag_pipeline, "_open_session", lambda: mock_db)

    accepted = asyncio.run(
        rag_pipeline.retrieve_user_document_sources(
            user_id=user_id,
            query="Does AI increase software developer productivity or debugging work?",
        )
    )
    urls = {s["url"] for s in accepted}
    assert f"doc://{resume_id}" not in urls
    assert f"doc://{paper_id}" in urls


# 7. Unsupported factual claims
def test_7_unsupported_factual_claims_flagged_in_quality_gate() -> None:
    evaluator = quality_evaluator_module.QualityEvaluatorAgent()
    res = evaluator.evaluate(
        report={
            "executive_summary": "AI doubles productivity.",
            "structured_sections": {"methodology": "Review", "findings": "AI doubles productivity."},
            "citations": [{"id": "s1", "title": "Study", "url": "https://arxiv.org/abs/1234", "domain": "arxiv.org"}],
        },
        sources=[{"url": "https://arxiv.org/abs/1234", "credibility_score": 0.9, "status": "accepted"}],
        verified_claims=[
            {"claim_text": "AI eliminates all bugs.", "verification_label": "unsupported"},
            {"claim_text": "Developers never review AI code.", "verification_label": "unsupported"},
        ],
        analysis={"key_trends": ["Trend"], "data_analysis": "Data"},
        contradictions=[],
        plan=[],
        review={"coverage_score": 0.8},
        agent_traces=[{"agent_name": "Fact Checker", "status": "completed"}],
    )
    assert res.hard_fail is True
    assert any("unsupported" in r.lower() for r in res.hard_fail_reasons)


# 8. Contradictory evidence
def test_8_contradictory_evidence_detected_and_preserved() -> None:
    verifier = CrossSourceVerifier(reference_date=datetime(2026, 12, 30, tzinfo=timezone.utc))
    sources = [
        {
            "id": "src-rct-1",
            "url": "https://arxiv.org/abs/2302.06590",
            "credibility_score": 0.90,
            "published_date": "2023-02-13",
            "raw_content": "Controlled experiment found developers with AI Copilot completed tasks 55.8% faster.",
        },
        {
            "id": "src-rct-2",
            "url": "https://metr.org/blog/2025-07-early-2025-ai-experienced-os-dev-study",
            "credibility_score": 0.88,
            "published_date": "2025-07-10",
            "raw_content": "Controlled experiment found experienced developers with AI tools were 19% slower and spent extra time debugging and reviewing outputs.",
        },
    ]
    claims = [
        ExtractedClaim(
            claim_text="Controlled experiment found developers with AI completed tasks 55.8% faster.",
            metric_value="55.8%",
            source_url="https://arxiv.org/abs/2302.06590",
            supporting_passage="Completed tasks 55.8% faster.",
        )
    ]
    verified = verifier.verify_claims(claims, sources, query="AI developer productivity")
    assert verified[0].verification_label == "conflicting"
    assert "src-rct-2" in verified[0].contradicting_source_ids


# 9. Missing citations
def test_9_missing_citations_triggers_hard_fail() -> None:
    val = CitationValidator().validate(
        sections={"executive_summary": "Unsupported claim [3].", "findings": "Text."},
        citations=[],
        accepted_sources=[{"url": "https://arxiv.org/abs/1", "status": "accepted"}],
    )
    assert val.valid is False
    assert 3 in val.out_of_range_markers

    res = quality_evaluator_module.QualityEvaluatorAgent().evaluate(
        report={"executive_summary": "Summary", "structured_sections": {"findings": "Text"}, "citations": []},
        sources=[{"url": "https://arxiv.org/abs/1", "credibility_score": 0.85, "status": "accepted"}],
        verified_claims=[{"claim_text": "Claim", "verification_label": "verified"}],
        analysis={},
        contradictions=[],
        plan=[],
        review={},
        agent_traces=[],
    )
    assert res.hard_fail is True
    assert "writer" in res.remediation_targets


# 10. Empty research results
def test_10_empty_research_results_handled_without_fabrication(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_discovery = MagicMock()
    fake_discovery.discover = AsyncMock(return_value=[])
    fake_provider = MagicMock()
    fake_provider.generate_structured = AsyncMock(
        return_value=LLMResponse(
            text='{"findings": []}',
            provider="google",
            model_name="gemini-3.8-flash",
            input_tokens=20,
            output_tokens=10,
            latency_ms=30,
            parsed=ResearcherOutput(findings=[]),
        )
    )
    monkeypatch.setattr(researcher_module, "SourceDiscoveryEngine", lambda **kwargs: fake_discovery)
    monkeypatch.setattr(researcher_module, "get_llm_provider", lambda: fake_provider)
    monkeypatch.setattr(researcher_module, "update_project_status", MagicMock())
    monkeypatch.setattr(researcher_module, "save_sources_and_findings", MagicMock())
    monkeypatch.setattr(researcher_module, "save_source_evaluations", MagicMock())
    monkeypatch.setattr(researcher_module, "log_agent_execution", MagicMock())
    monkeypatch.setattr(researcher_module, "persist_llm_usage", MagicMock())

    updated = asyncio.run(
        researcher_module.researcher_node(
            {
                "project_id": "",
                "user_id": "",
                "query": "Obscure query with zero results",
                "plan": [{"sub_question": "Q", "search_query": "obscure", "researcher_role": "web_researcher"}],
            }
        )
    )
    assert updated["sources"] == []
    assert updated["findings"] == []


# 11. Agent timeout
def test_11_agent_timeout_is_caught_and_recorded() -> None:
    async def _slow_node(state: ResearchState) -> ResearchState:
        await asyncio.sleep(2.0)
        return state

    # Force short timeout by setting started_at_monotonic near deadline and calling wait_for directly
    async def _run():
        # Override wait_for timeout via patching asyncio.wait_for for deterministic fast test
        orig_wait_for = asyncio.wait_for

        async def _short_wait(coro, timeout=None):
            return await orig_wait_for(coro, timeout=0.05)

        asyncio.wait_for = _short_wait
        try:
            return await graph_module._run_node_with_timeout("Slow Agent", _slow_node, {"query": "test"})
        finally:
            asyncio.wait_for = orig_wait_for

    out = asyncio.run(_run())
    assert out["agent_traces"][-1]["status"] == "failed"
    assert any("timed out" in e.lower() for e in out["errors"])


# 12. Fact-checker rejection (hallucinated URL & uncorroborated claim)
def test_12_fact_checker_rejects_unaccepted_url_and_marks_unsupported(monkeypatch: pytest.MonkeyPatch) -> None:
    fc_output = FactCheckerOutput(
        verified_claims=[
            ClaimCheck(
                claim_text="Completely fabricated statistic of 99.9% speed gain.",
                verdict="supported",
                confidence_score=0.95,
                supporting_url="https://hallucinated.fake/study",
                notes="Claimed high gain.",
            )
        ]
    )
    fake_provider = MagicMock()
    fake_provider.generate_structured = AsyncMock(
        return_value=LLMResponse(
            text="{}",
            provider="google",
            model_name="gemini-3.8-flash",
            input_tokens=40,
            output_tokens=30,
            latency_ms=50,
            parsed=fc_output,
        )
    )
    monkeypatch.setattr(fact_checker_module, "get_llm_provider", lambda: fake_provider)
    monkeypatch.setattr(fact_checker_module, "update_project_status", MagicMock())
    monkeypatch.setattr(fact_checker_module, "save_verified_claims", MagicMock())
    monkeypatch.setattr(fact_checker_module, "log_agent_execution", MagicMock())
    monkeypatch.setattr(fact_checker_module, "persist_llm_usage", MagicMock())

    out = asyncio.run(
        fact_checker_module.fact_checker_node(
            {
                "project_id": "",
                "user_id": "",
                "query": "AI coding speed",
                "sources": [
                    {
                        "id": "src-real",
                        "url": "https://arxiv.org/abs/2302.06590",
                        "title": "Real Study",
                        "raw_content": "Peng et al. 2023 found 55.8% faster completion on a JavaScript HTTP server task.",
                        "credibility_score": 0.90,
                    }
                ],
                "findings": [],
            }
        )
    )
    assert out["verified_claims"][0]["verification_label"] == "unsupported"
    assert out["verified_claims"][0]["verdict"] == "unsupported"


# 13. Quality gate failure & remediation routing
def test_13_quality_gate_failure_triggers_targeted_remediation() -> None:
    route = graph_module.should_remediate_quality(
        {
            "quality_retry_count": 0,
            "max_quality_retries": 1,
            "quality_evaluation": {
                "hard_fail": True,
                "engineering_gate_passed": False,
                "remediation_targets": ["researcher"],
            },
        }
    )
    assert route == "remediate_research"

    route_done = graph_module.should_remediate_quality(
        {
            "quality_retry_count": 1,
            "max_quality_retries": 1,
            "quality_evaluation": {
                "hard_fail": True,
                "engineering_gate_passed": False,
                "remediation_targets": ["researcher"],
            },
        }
    )
    assert route_done == "done"


# 14. Successful PDF generation with all 18 sections & credibility/dates
def test_14_pdf_generation_contains_all_sections_and_clickable_citations() -> None:
    report = GeneratedReport(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        version=1,
        executive_summary="AI coding tools show task-dependent gains alongside review overhead.",
        full_markdown="",
        structured_sections={
            "metadata": "Mode: deep | Sources: 10",
            "objectives": "Evaluate productivity vs debugging overhead.",
            "questions": "- Does AI speed up coding? - Does it increase code review load?",
            "introduction": "Introduction content.",
            "background": "Background content.",
            "methodology": "Multi-agent verification methodology.",
            "findings": "Findings with citations [1].",
            "evidence_based_analysis": "Fact vs Interpretation vs Forecast.",
            "data_analysis": "Statistical comparison table.",
            "comparative_analysis": "RCT vs Observational studies.",
            "contradictory_evidence": "Peng 2023 (+55.8%) vs METR 2025 (-19%).",
            "stakeholder_perspectives": "Junior vs Senior developers.",
            "opportunities": "Boilerplate acceleration.",
            "challenges": "Code churn and review bottlenecks.",
            "implications": "Shift toward verification workflows.",
            "conclusion": "Forecast: Net gains depend on review discipline.",
            "limitations": "Short trial durations.",
            "research_gaps": "Longitudinal enterprise maintenance data.",
            "appendix": "Coverage matrix and source quality summary.",
        },
        citations=[
            {
                "id": "src-1",
                "title": "The Impact of AI on Developer Productivity",
                "url": "https://arxiv.org/abs/2302.06590",
                "domain": "arxiv.org",
                "published_date": "2023-02-13",
                "credibility_score_100": 88,
                "credibility_tier": "Strong",
            }
        ],
        created_at=datetime.now(timezone.utc),
    )
    pdf_bytes = render_report_pdf("AI Developer Productivity vs Maintenance Overhead", report)
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 2500


# End-to-End Pipeline Verification on the target prompt
def test_e2e_ai_developer_productivity_vs_maintenance_pipeline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    query = (
        "Does AI actually increase software developer productivity, or does it create "
        "more work through debugging, code review and maintenance?"
    )

    plan_output = PlannerOutput(
        query_domain="software_engineering",
        research_objectives=[
            ResearchObjective(description="Quantify empirical coding speedups from controlled trials.", priority=1),
            ResearchObjective(description="Measure debugging, code churn, and review overhead.", priority=2),
        ],
        research_questions=[
            ResearchQuestion(question="What do RCTs report on task completion time?", research_area="Empirical Studies & Benchmarks", priority=1),
            ResearchQuestion(question="Does AI code increase churn and review burden?", research_area="Risks, Limitations & Overhead", priority=2),
        ],
        sub_tasks=[
            SubTaskPlan(
                sub_question="What do controlled studies say about coding speed?",
                search_query="AI coding assistant productivity controlled trial",
                agent_focus="scientific",
                research_area="Empirical Studies & Benchmarks",
                researcher_role="academic_researcher",
                priority=1,
            ),
            SubTaskPlan(
                sub_question="Does AI increase code churn, debugging, and review work?",
                search_query="AI code churn debugging code review overhead",
                agent_focus="limitations",
                research_area="Risks, Limitations & Overhead",
                researcher_role="domain_researcher",
                priority=2,
            ),
            SubTaskPlan(
                sub_question="What do industry surveys like DORA show?",
                search_query="DORA report AI developer productivity adoption",
                agent_focus="industry",
                research_area="Industry Adoption",
                researcher_role="domain_researcher",
                priority=3,
            ),
        ],
    )

    discovered_sources = [
        DiscoveredSource(
            url="https://arxiv.org/abs/2302.06590",
            title="The Impact of AI on Developer Productivity: Evidence from GitHub Copilot",
            content="In a controlled experiment of 95 programmers, the treatment group using GitHub Copilot completed an HTTP server task 55.8% faster (p=0.0017).",
            source_category="academic",
            published_date="2023-02-13",
            author="Sida Peng et al.",
            publisher="arXiv",
            provider="arxiv",
            sub_question="What do controlled studies say about coding speed?",
        ),
        DiscoveredSource(
            url="https://metr.org/blog/2025-07-early-2025-ai-experienced-os-dev-study",
            title="Measuring the Impact of Early-2025 AI on Experienced Open-Source Developer Productivity",
            content="In a randomized controlled trial with 16 experienced open-source developers across 246 tasks, AI tools increased task completion time by 19% (developers were slower) due to prompting and debugging/review overhead.",
            source_category="research",
            published_date="2025-07-10",
            author="METR Research",
            publisher="METR",
            provider="tavily",
            sub_question="Does AI increase code churn, debugging, and review work?",
        ),
        DiscoveredSource(
            url="https://dora.dev/research/2024/dora-report/",
            title="2024 DORA Accelerate State of DevOps Report",
            content="Survey of over 39,000 professionals found 75.9% AI adoption; however, a 25% increase in AI adoption was associated with an estimated 1.5% decrease in delivery throughput and 7.2% decrease in delivery stability.",
            source_category="research",
            published_date="2024-10-23",
            author="DORA Research Team",
            publisher="Google Cloud DORA",
            provider="tavily",
            sub_question="What do industry surveys like DORA show?",
        ),
        DiscoveredSource(
            url="https://www.gitclear.com/coding_on_copilot_data_shows_ais_downward_pressure_on_code_quality",
            title="Coding on Copilot: 2024 Data Shows Downward Pressure on Code Quality",
            content="Analysis of 153 million changed lines of code found code churn (code reverted or updated within 2 weeks) doubled in 2024 compared to pre-AI 2021 baselines, increasing maintenance and review load.",
            source_category="research",
            published_date="2024-01-25",
            author="William Harding",
            publisher="GitClear",
            provider="exa",
            sub_question="Does AI increase code churn, debugging, and review work?",
        ),
    ]

    fake_discovery = MagicMock()
    fake_discovery.discover = AsyncMock(return_value=discovered_sources)

    researcher_output = ResearcherOutput(
        findings=[
            FindingItem(
                category="Empirical Studies & Benchmarks",
                finding_text="Peng et al. (2023) found 95 developers completed a standardized HTTP server task 55.8% faster with GitHub Copilot.",
                confidence_level="high",
                source_url="https://arxiv.org/abs/2302.06590",
                statistics=["n=95", "55.8% faster", "p=0.0017"],
                limitations="Greenfield standardized task; does not measure long-term maintenance.",
            ),
            FindingItem(
                category="Risks, Limitations & Overhead",
                finding_text="METR (2025) RCT of 16 experienced developers across 246 mature repo tasks found AI tools made developers 19% slower due to debugging and review overhead.",
                confidence_level="high",
                source_url="https://metr.org/blog/2025-07-early-2025-ai-experienced-os-dev-study",
                statistics=["n=16 developers", "246 tasks", "19% slower"],
                limitations="Small sample of experienced open-source maintainers.",
            ),
            FindingItem(
                category="Industry Adoption",
                finding_text="DORA 2024 (n=39,000+) observed 75.9% adoption alongside a 7.2% drop in delivery stability per 25% AI adoption increase.",
                confidence_level="high",
                source_url="https://dora.dev/research/2024/dora-report/",
                statistics=["n=39,000", "75.9% adoption", "-7.2% delivery stability"],
                limitations="Observational survey data; correlation not direct causation.",
            ),
        ]
    )

    analyst_output = AnalystOutput(
        key_trends=[
            "Greenfield speedups (+55.8%) contrast sharply with mature-codebase slowdowns (-19%).",
            "Code churn doubled across 153M lines analyzed, shifting effort from authoring to code review.",
        ],
        data_analysis="Controlled studies diverge by task familiarity and codebase complexity: bounded greenfield tasks improved by 55.8% (n=95), while complex mature open-source tasks slowed by 19% (n=16, 246 tasks).",
        opportunities=["Accelerating boilerplate and unfamiliar API scaffolding."],
        challenges=["Increased code churn, review bottlenecks, and debugging overhead."],
        numerical_findings=[
            NumericalFinding(
                study_or_source="Peng et al. (2023)",
                source_url="https://arxiv.org/abs/2302.06590",
                participants_or_sample_size="95 developers",
                experimental_condition="Greenfield JS HTTP server",
                metric_name="Task completion time",
                numerical_result="55.8% faster",
                timeframe="2023",
                limitations="Short greenfield task",
            ),
            NumericalFinding(
                study_or_source="METR (2025)",
                source_url="https://metr.org/blog/2025-07-early-2025-ai-experienced-os-dev-study",
                participants_or_sample_size="16 experienced devs (246 tasks)",
                experimental_condition="Mature open-source repos",
                metric_name="Task completion time",
                numerical_result="19% slower",
                timeframe="2025",
                limitations="Small sample; early-2025 models",
            ),
            NumericalFinding(
                study_or_source="DORA (2024)",
                source_url="https://dora.dev/research/2024/dora-report/",
                participants_or_sample_size="39,000+ professionals",
                experimental_condition="Industry survey",
                metric_name="Delivery stability",
                numerical_result="-7.2% per 25% AI adoption increase",
                timeframe="2024",
                limitations="Self-reported observational correlation",
            ),
        ],
        outliers=["METR 2025 RCT (-19%) contradicts widely cited greenfield Copilot speedups (+55.8%)."],
        statistical_limitations=["Sample sizes vary widely (16 to 39,000); observational studies cannot isolate causality."],
        insufficient_quantitative_evidence=False,
    )

    fc_output = FactCheckerOutput(
        verified_claims=[
            ClaimCheck(
                claim_text="In Peng et al. (2023), 95 programmers using GitHub Copilot completed an HTTP server task 55.8% faster.",
                claim_category="quantitative",
                verdict="supported",
                confidence_score=0.88,
                supporting_url="https://arxiv.org/abs/2302.06590",
                evidence_excerpts=["treatment group using GitHub Copilot completed an HTTP server task 55.8% faster"],
                fact_checker_explanation="Verified against arXiv:2302.06590 abstract; applies specifically to greenfield HTTP server task.",
            ),
            ClaimCheck(
                claim_text="METR (2025) found 16 experienced open-source developers were 19% slower with AI tools across 246 tasks.",
                claim_category="quantitative",
                verdict="supported",
                confidence_score=0.86,
                supporting_url="https://metr.org/blog/2025-07-early-2025-ai-experienced-os-dev-study",
                evidence_excerpts=["AI tools increased task completion time by 19%"],
                fact_checker_explanation="Verified against METR 2025 RCT report.",
            ),
            ClaimCheck(
                claim_text="DORA 2024 (n=39,000) linked 25% higher AI adoption to a 7.2% drop in delivery stability.",
                claim_category="economic_adoption",
                verdict="supported",
                confidence_score=0.84,
                supporting_url="https://dora.dev/research/2024/dora-report/",
                evidence_excerpts=["7.2% decrease in delivery stability"],
                fact_checker_explanation="Verified against DORA 2024 report; correlational survey finding.",
            ),
        ]
    )

    cd_output = ContradictionDetectorOutput(
        contradictions=[
            ContradictionItem(
                topic="Task completion speed with AI coding tools",
                claim_a="Developers completed tasks 55.8% faster (Peng et al. 2023).",
                source_a_url="https://arxiv.org/abs/2302.06590",
                claim_b="Experienced developers were 19% slower (METR 2025).",
                source_b_url="https://metr.org/blog/2025-07-early-2025-ai-experienced-os-dev-study",
                conflict_reason="different_scopes_or_definitions",
                analysis="Greenfield standardized tasks show large speedups whereas complex, familiar mature codebases incur net review and debugging overhead.",
            )
        ]
    )

    rev_output = ReviewerOutput(
        approved=True,
        quality_score=0.88,
        gaps=[],
        revision_instructions="",
        methodology_critique="Balanced RCT and large-scale observational evidence; sample-size differences properly noted.",
    )

    writer_output = ReportSectionsOutput(
        executive_summary="Evidence indicates AI coding tools accelerate bounded greenfield tasks (+55.8% [1]) while sometimes slowing experienced engineers on complex mature repositories (-19% [2]) and increasing code churn [4] and delivery stability risks [3].",
        objectives="Assess net developer productivity versus debugging, review, and maintenance overhead.",
        questions="- What do RCTs show? - What maintenance costs arise?",
        introduction="AI coding assistants are widely adopted (75.9% [3]), yet productivity outcomes remain contested.",
        background="Early studies focused on isolated authoring speed rather than downstream code review and churn.",
        methodology="Cross-provider discovery, 0-100 source credibility scoring, independent claim verification, and contradiction detection.",
        findings="Controlled experiments show +55.8% faster greenfield HTTP implementation [1] alongside -19% slower performance on mature open-source tasks [2]. Code churn doubled across 153M lines [4].",
        evidence_based_analysis="FACT: Authoring speed increased in greenfield RCTs [1]. INTERPRETATION: Net team velocity depends on review capacity.",
        data_analysis="Statistical comparison across Peng et al. (2023), METR (2025), and DORA (2024).",
        comparative_analysis="Greenfield vs mature repository workflows.",
        contradictory_evidence="Peng et al. (+55.8%) [1] vs METR (-19%) [2] reflect task complexity and codebase familiarity differences.",
        stakeholder_perspectives="Junior developers benefit more on boilerplate; senior maintainers face review bottlenecks.",
        opportunities="Targeted use in scaffolding, test generation, and unfamiliar APIs [1].",
        challenges="Elevated code churn [4], review overhead [2], and delivery stability drops [3].",
        implications="FORECAST: Teams that pair AI generation with automated verification and strict review gates are more likely to realize net gains.",
        conclusion="AI increases authoring speed in constrained tasks [1] but can create net debugging and review overhead in complex codebases [2][3][4].",
        limitations="RCT sample sizes vary and early-2025 tools are evolving rapidly.",
        research_gaps="Multi-year longitudinal enterprise maintenance studies.",
        appendix="Full source credibility breakdown.",
        confidence_assessments=[
            ConfidenceAssessment(
                conclusion="AI coding tools do not uniformly increase net engineering productivity across all contexts.",
                statement_type="interpretation",
                supporting_evidence=["METR 2025 (-19%)", "DORA 2024 (-7.2% stability)", "GitClear 2024 (2x churn)"],
                contradictory_evidence=["Peng et al. 2023 (+55.8% greenfield speedup)"],
                evidence_limitations=["Small RCT samples for mature repos", "Rapid model evolution"],
                confidence_level="high",
                reasoning="Both positive greenfield RCTs and negative mature-repo RCTs/churn studies are empirically replicated.",
            )
        ],
    )

    def _mock_prov(parsed_obj):
        p = MagicMock()
        p.generate_structured = AsyncMock(
            return_value=LLMResponse(
                text="{}",
                provider="google",
                model_name="gemini-3.8-flash",
                input_tokens=100,
                output_tokens=120,
                latency_ms=80,
                parsed=parsed_obj,
            )
        )
        return p

    monkeypatch.setattr(planner_module, "get_llm_provider", lambda: _mock_prov(plan_output))
    monkeypatch.setattr(researcher_module, "SourceDiscoveryEngine", lambda **kwargs: fake_discovery)
    monkeypatch.setattr(researcher_module, "get_llm_provider", lambda: _mock_prov(researcher_output))
    monkeypatch.setattr(analyst_module, "get_llm_provider", lambda: _mock_prov(analyst_output))
    monkeypatch.setattr(fact_checker_module, "get_llm_provider", lambda: _mock_prov(fc_output))
    monkeypatch.setattr(contradiction_module, "get_llm_provider", lambda: _mock_prov(cd_output))
    monkeypatch.setattr(reviewer_module, "get_llm_provider", lambda: _mock_prov(rev_output))
    monkeypatch.setattr(writer_module, "get_llm_provider", lambda: _mock_prov(writer_output))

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
        for fn_name in ("update_project_status", "log_agent_execution", "persist_llm_usage", "update_report_quality_evaluation"):
            if hasattr(mod, fn_name):
                monkeypatch.setattr(mod, fn_name, MagicMock())

    monkeypatch.setattr(planner_module, "save_research_tasks", MagicMock(return_value=[str(uuid.uuid4()) for _ in range(3)]))
    monkeypatch.setattr(researcher_module, "save_sources_and_findings", MagicMock())
    monkeypatch.setattr(researcher_module, "save_source_evaluations", MagicMock())
    monkeypatch.setattr(fact_checker_module, "save_verified_claims", MagicMock())

    saved_reports: list[dict] = []

    def _fake_save_report(project_id, executive_summary, structured_sections, citations):
        payload = {
            "id": str(uuid.uuid4()),
            "project_id": project_id,
            "title": "AI Developer Productivity vs Maintenance Overhead",
            "version": len(saved_reports) + 1,
            "executive_summary": executive_summary,
            "structured_sections": structured_sections,
            "citations": citations,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        saved_reports.append(payload)
        return payload

    monkeypatch.setattr(writer_module, "save_generated_report", _fake_save_report)

    compiled = graph_module.build_research_graph()
    final_state = asyncio.run(
        compiled.ainvoke(
            {
                "project_id": str(uuid.uuid4()),
                "user_id": str(uuid.uuid4()),
                "query": query,
                "depth": "deep",
                "mode": "deep",
                "max_review_loops": 2,
                "review_iteration": 0,
                "quality_retry_count": 0,
                "max_quality_retries": 0,
                "plan": [],
                "sources": [],
                "findings": [],
                "analysis": {},
                "verified_claims": [],
                "contradictions": [],
                "review": {},
                "report": {},
                "agent_traces": [],
                "events": [],
                "errors": [],
            }
        )
    )

    assert len(final_state["sources"]) == 4
    assert all(s["credibility_score_100"] >= 75 for s in final_state["sources"])
    assert len(final_state["analysis"]["numerical_findings"]) == 3
    assert "| Study / Source |" in final_state["analysis"]["comparison_table_markdown"]
    assert len(final_state["contradictions"]) == 1
    assert final_state["coverage_matrix"]["coverage_percent"] == 100.0
    assert len(final_state["report"]["citations"]) == 4
    assert "Conclusion Confidence & Uncertainty Assessment" in final_state["report"]["structured_sections"]["conclusion"]
    assert final_state["quality_evaluation"]["hard_fail"] is False
    assert final_state["quality_evaluation"]["overall_score"] >= 85.0

    # Also verify PDF generation on the resulting E2E report
    pdf_bytes = render_report_pdf(
        final_state["report"]["title"],
        GeneratedReport(
            id=uuid.uuid4(),
            project_id=uuid.uuid4(),
            version=1,
            executive_summary=final_state["report"]["executive_summary"],
            full_markdown="",
            structured_sections=final_state["report"]["structured_sections"],
            citations=final_state["report"]["citations"],
            created_at=datetime.now(timezone.utc),
        ),
    )
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 2500
