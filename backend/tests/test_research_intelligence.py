import asyncio
from datetime import datetime, timezone
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
import uuid

from fastapi.testclient import TestClient
import httpx
import pytest

from app.agents import researcher as researcher_module
from app.agents.state import FindingItem, ResearchState, ResearcherOutput
from app.api.deps import get_current_user
from app.core.database import get_db
from app.main import app
from app.services.llm.base import LLMResponse
from app.services.research import (
    DiscoveredSource,
    SearchResultItem,
    SourceCredibilityEngine,
    SourceDiscoveryEngine,
    SourceRelevanceEngine,
    is_academic_query,
)


def _make_mock_transport(handlers: dict[str, httpx.Response | Exception]) -> httpx.MockTransport:
    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        for prefix, result in handlers.items():
            if url.startswith(prefix):
                if isinstance(result, Exception):
                    raise result
                return result
        return httpx.Response(404, json={"error": "not mocked"})

    return httpx.MockTransport(_handler)


def test_multi_source_discovery_normalization_web_tavily_exa_arxiv_and_s2() -> None:
    arxiv_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>http://arxiv.org/abs/2601.01234v1</id>
        <published>2026-02-10T00:00:00Z</published>
        <title>Scalable Sparse Attention for Scientific Foundation Models</title>
        <summary>We present an empirical study of sparse attention reducing GPU memory by 42% on long-context scientific benchmarks.</summary>
        <author><name>A. Sharma</name></author>
        <author><name>M. Chen</name></author>
      </entry>
    </feed>"""

    s2_json = {
        "data": [
            {
                "title": "Benchmarking Clinical Language Models on Biomedical QA",
                "abstract": "A peer-reviewed evaluation of clinical NLP models across 12 medical datasets with 95% confidence intervals.",
                "url": "https://www.semanticscholar.org/paper/abc123?utm_source=api",
                "year": 2026,
                "publicationDate": "2026-03-01",
                "venue": "Nature Medicine",
                "authors": [{"name": "Dr. R. Patel"}],
            }
        ]
    }

    tavily_json = {
        "results": [
            {
                "title": "National AI Research Cloud Deployment Report",
                "url": "https://indiaai.gov.in/reports/compute-2026/?utm_medium=web",
                "content": "Official ministry report detailing 18,000 GPUs allocated for academic AI research in 2026.",
                "published_date": "2026-04-15",
            }
        ]
    }

    exa_json = {
        "results": [
            {
                "title": "Independent Review of Sovereign AI Compute Benchmarks",
                "url": "https://www.reuters.com/technology/sovereign-ai-compute-2026/?fbclid=xyz",
                "text": "Reuters analysis citing independent energy and chip supply figures for 2026 data centers.",
                "publishedDate": "2026-05-01T12:00:00Z",
                "author": "Jane Reporter",
            }
        ]
    }

    transport = _make_mock_transport(
        {
            "https://api.tavily.com/search": httpx.Response(200, json=tavily_json),
            "https://api.exa.ai/search": httpx.Response(200, json=exa_json),
            "https://export.arxiv.org/api/query": httpx.Response(
                200, text=arxiv_xml, headers={"Content-Type": "application/atom+xml"}
            ),
            "https://api.semanticscholar.org/graph/v1/paper/search": httpx.Response(
                200, json=s2_json
            ),
        }
    )

    assert is_academic_query("scientific AI model benchmarks") is True

    async def _run() -> list[DiscoveredSource]:
        async with httpx.AsyncClient(transport=transport) as client:
            engine = SourceDiscoveryEngine(
                tavily_api_key="test-tavily",
                exa_api_key="test-exa",
                http_client=client,
                retry_backoff_seconds=0.0,
            )
            return await engine.discover("scientific AI model benchmarks", max_results_per_provider=3)

    sources = asyncio.run(_run())
    providers = {s.provider for s in sources}
    assert providers == {"tavily", "exa", "arxiv", "semantic_scholar"}

    by_provider = {s.provider: s for s in sources}
    assert by_provider["tavily"].source_category == "government"
    assert by_provider["tavily"].canonical_url == "https://indiaai.gov.in/reports/compute-2026"
    assert by_provider["exa"].source_category == "news"
    assert by_provider["exa"].author == "Jane Reporter"
    assert by_provider["exa"].canonical_url == "https://reuters.com/technology/sovereign-ai-compute-2026"
    assert by_provider["arxiv"].source_category == "academic"
    assert by_provider["arxiv"].publisher == "arXiv"
    assert by_provider["arxiv"].author == "A. Sharma, M. Chen"
    assert by_provider["semantic_scholar"].source_category == "academic"
    assert by_provider["semantic_scholar"].publisher == "Nature Medicine"
    assert by_provider["semantic_scholar"].published_date is not None


def test_graceful_fallback_when_keys_missing_or_provider_times_out() -> None:
    fake_web_engine = MagicMock()
    fake_web_engine.search = AsyncMock(
        return_value=[
            SearchResultItem(
                title="Fallback DDG Article on Quantum Error Correction",
                url="https://example.org/quantum-qec",
                normalized_url="https://example.org/quantum-qec",
                domain="example.org",
                snippet="Fallback search result describing topological surface codes.",
            )
        ]
    )

    # Tavily times out, Semantic Scholar returns HTTP 429, arXiv succeeds
    arxiv_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>https://arxiv.org/abs/2602.09999</id>
        <published>2026-02-20T00:00:00Z</published>
        <title>Fault-Tolerant Quantum Error Correction Thresholds</title>
        <summary>Experimental study demonstrating logical error suppression in quantum processors.</summary>
        <author><name>K. Rao</name></author>
      </entry>
    </feed>"""

    transport = _make_mock_transport(
        {
            "https://api.tavily.com/search": httpx.ReadTimeout("timed out"),
            "https://api.semanticscholar.org/graph/v1/paper/search": httpx.Response(
                429, json={"error": "rate limited"}, headers={"Retry-After": "0"}
            ),
            "https://export.arxiv.org/api/query": httpx.Response(200, text=arxiv_xml),
        }
    )

    async def _run() -> tuple[list[DiscoveredSource], list[DiscoveredSource]]:
        async with httpx.AsyncClient(transport=transport) as client:
            no_keys_engine = SourceDiscoveryEngine(
                web_engine=fake_web_engine,
                tavily_api_key="",
                exa_api_key="",
                http_client=client,
                max_retries=2,
                retry_backoff_seconds=0.0,
            )
            res_no_keys = await no_keys_engine.discover("quantum error correction paper")

            timeout_engine = SourceDiscoveryEngine(
                web_engine=fake_web_engine,
                tavily_api_key="key-set-but-times-out",
                exa_api_key="",
                http_client=client,
                max_retries=2,
                retry_backoff_seconds=0.0,
            )
            res_timeout = await timeout_engine.discover("quantum error correction paper")
            return res_no_keys, res_timeout

    res_no_keys, res_timeout = asyncio.run(_run())
    assert {s.provider for s in res_no_keys} == {"ddgs", "arxiv"}
    assert {s.provider for s in res_timeout} == {"ddgs", "arxiv"}


def test_relevance_engine_rejects_noise_and_deduplicates_g20_regression() -> None:
    query = "G20 Summit 2026"
    ref_date = datetime(2026, 12, 16, tzinfo=timezone.utc)
    engine = SourceRelevanceEngine(reference_date=ref_date)

    candidates = [
        # Regression: dictionary definition of "Tell" for a G20 query MUST be rejected
        DiscoveredSource(
            url="https://www.merriam-webster.com/dictionary/tell",
            title="Tell Definition & Meaning - Merriam-Webster",
            snippet="The meaning of TELL is to relate in detail : narrate. How to use tell in a sentence.",
            provider="ddgs",
        ),
        # Disambiguation page MUST be rejected
        DiscoveredSource(
            url="https://en.wikipedia.org/wiki/Tell_(disambiguation)",
            title="Tell (disambiguation)",
            snippet="Tell may refer to: Tell (archaeology), an artificial mound; William Tell.",
            provider="wikipedia",
        ),
        # Paywalled stub MUST be rejected
        DiscoveredSource(
            url="https://example.com/g20-paywall",
            title="G20 Summit 2026 Leaders Statement",
            snippet="Subscribe to read full coverage. Sign in to continue reading.",
            provider="ddgs",
        ),
        # Off-topic page MUST be rejected
        DiscoveredSource(
            url="https://example.com/archaeology-tell",
            title="Ancient Levantine Tell Excavations",
            snippet="Archaeological mound layers from the Bronze Age show early pottery settlements.",
            provider="ddgs",
        ),
        # Legitimate primary G20 2026 source (with tracking param)
        DiscoveredSource(
            url="https://www.g20.org/en/summit-2026/declarations?utm_source=newsletter",
            title="G20 Summit 2026 Official Leaders Declaration",
            snippet=(
                "The G20 Summit 2026 convened heads of state to adopt commitments on multilateral "
                "development bank reform, AI governance, and climate finance."
            ),
            content=(
                "At the G20 Summit 2026, member nations endorsed a joint framework addressing "
                "global debt restructuring, sovereign digital infrastructure, and clean energy transitions."
            ),
            source_category="international_org",
            published_date="2026-11-18",
            publisher="G20",
            provider="tavily",
        ),
        # Exact canonical URL duplicate of the accepted G20 source
        DiscoveredSource(
            url="https://g20.org/en/summit-2026/declarations#top",
            title="G20 Summit 2026 Official Leaders Declaration",
            snippet="G20 Summit 2026 commitments on debt and climate finance.",
            source_category="international_org",
            published_date="2026-11-18",
            provider="ddgs",
        ),
        # Near-duplicate syndicated content from a different URL
        DiscoveredSource(
            url="https://mirror.example.net/g20-summit-2026-copy",
            title="G20 Summit 2026 Official Leaders Declaration",
            snippet=(
                "At the G20 Summit 2026, member nations endorsed a joint framework addressing "
                "global debt restructuring, sovereign digital infrastructure, and clean energy transitions."
            ),
            content=(
                "At the G20 Summit 2026, member nations endorsed a joint framework addressing "
                "global debt restructuring, sovereign digital infrastructure, and clean energy transitions."
            ),
            source_category="news",
            published_date="2026-11-19",
            provider="exa",
        ),
        # Independent news coverage (different content & publisher) -> SHOULD BE ACCEPTED
        DiscoveredSource(
            url="https://www.reuters.com/world/g20-summit-2026-climate-debt-deal-2026-11-19/",
            title="G20 Summit 2026 reaches compromise on climate finance and trade",
            snippet=(
                "Independent reporting from Reuters shows G20 Summit 2026 delegates negotiated "
                "a $180 billion climate lending expansion after late-night talks."
            ),
            content=(
                "Reuters correspondents report that G20 Summit 2026 finance ministers agreed on "
                "an $180 billion multilateral lending target, though civil society groups argued "
                "grant ratios remained below 25%."
            ),
            source_category="news",
            published_date="2026-11-19",
            author="Elena Vance",
            publisher="Reuters",
            provider="exa",
        ),
    ]

    result = engine.evaluate(candidates, query=query)

    accepted_urls = {s.canonical_url for s in result.accepted}
    assert accepted_urls == {
        "https://g20.org/en/summit-2026/declarations",
        "https://reuters.com/world/g20-summit-2026-climate-debt-deal-2026-11-19",
    }

    rejected_by_url = {s.url: s for s in result.rejected}
    assert len(result.rejected) == 6

    tell_rej = rejected_by_url["https://www.merriam-webster.com/dictionary/tell"]
    assert tell_rej.status == "rejected"
    assert "dictionary" in tell_rej.decision_reason.lower()

    disambig_rej = rejected_by_url["https://en.wikipedia.org/wiki/Tell_(disambiguation)"]
    assert "disambiguation" in disambig_rej.decision_reason.lower()

    paywall_rej = rejected_by_url["https://example.com/g20-paywall"]
    assert "paywall" in paywall_rej.decision_reason.lower() or "stub" in paywall_rej.decision_reason.lower()

    offtopic_rej = rejected_by_url["https://example.com/archaeology-tell"]
    assert "off-topic" in offtopic_rej.decision_reason.lower()

    url_dup_rej = rejected_by_url["https://g20.org/en/summit-2026/declarations#top"]
    assert "duplicate canonical url" in url_dup_rej.decision_reason.lower()

    near_dup_rej = rejected_by_url["https://mirror.example.net/g20-summit-2026-copy"]
    assert "near-duplicate" in near_dup_rej.decision_reason.lower()


def test_credibility_engine_scores_all_six_dimensions_and_independence() -> None:
    ref_date = datetime(2026, 12, 16, tzinfo=timezone.utc)
    relevance_engine = SourceRelevanceEngine(reference_date=ref_date)
    credibility_engine = SourceCredibilityEngine(reference_date=ref_date)

    discovered = [
        DiscoveredSource(
            url="https://www.pib.gov.in/PressReleasePage.aspx?PRID=202601",
            title="Government Releases AI Compute Impact Assessment 2026",
            content=(
                "Official ministry report states 18,400 GPUs were deployed across 14 clusters in 2026, "
                "reducing academic training costs by 40% according to the primary dataset."
            ),
            source_category="government",
            published_date="2026-10-01",
            publisher="Press Information Bureau",
            provider="tavily",
        ),
        DiscoveredSource(
            url="https://www.reuters.com/technology/ai-compute-analysis-2026/",
            title="Independent Analysis of AI Compute Impact and Grid Bottlenecks",
            content=(
                "According to a 2026 industry survey of 120 data centers, power constraints delayed "
                "28% of planned GPU deployments despite national subsidies."
            ),
            source_category="news",
            published_date="2026-10-15",
            author="Rohan Sen",
            publisher="Reuters",
            provider="exa",
        ),
        DiscoveredSource(
            url="https://www.reuters.com/technology/ai-compute-subsidies-followup-2026/",
            title="Second Reuters Report on AI Compute Subsidies",
            content=(
                "A follow-up Reuters report notes semiconductor lead times averaged 22 weeks in 2026."
            ),
            source_category="news",
            published_date="2026-11-01",
            author="Rohan Sen",
            publisher="Reuters",
            provider="exa",
        ),
    ]

    rel_res = relevance_engine.evaluate(
        discovered, query="AI compute impact analysis and challenges 2026"
    )
    assert len(rel_res.accepted) == 3

    credible = credibility_engine.evaluate(
        rel_res.accepted, query="AI compute impact analysis and challenges 2026"
    )
    assert len(credible) == 3

    by_url = {c.url: c for c in credible}
    for item in credible:
        assert 0.0 <= item.credibility_score <= 1.0
        for dim_name in (
            "authority",
            "relevance",
            "recency",
            "evidence",
            "transparency",
            "independence",
        ):
            dim = getattr(item.credibility, dim_name)
            assert 0.0 <= dim.score <= 1.0
            assert len(dim.rationale) > 10

    gov_item = by_url["https://www.pib.gov.in/PressReleasePage.aspx?PRID=202601"]
    reuters_1 = by_url["https://www.reuters.com/technology/ai-compute-analysis-2026/"]
    assert "independent" in gov_item.credibility.authority.rationale.lower()
    # Unique publisher (PIB) should score higher on independence than duplicated publisher (Reuters x2)
    assert gov_item.credibility.independence.score > reuters_1.credibility.independence.score


def test_researcher_node_integrates_intelligence_engines_and_filters_rejected(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    accepted_candidate = DiscoveredSource(
        url="https://www.g20.org/en/summit-2026/outcomes?utm_source=share",
        title="G20 Summit 2026 Outcomes and Economic Agenda",
        snippet="Official G20 Summit 2026 communique outlining digital public infrastructure commitments.",
        content=(
            "The G20 Summit 2026 leaders adopted a measurable framework across 19 countries and 2 unions "
            "allocating $45 billion toward resilient supply chains and AI safety standards."
        ),
        source_category="international_org",
        published_date="2026-11-20",
        publisher="G20 Secretariat",
        provider="tavily",
    )
    rejected_candidate = DiscoveredSource(
        url="https://www.merriam-webster.com/dictionary/tell",
        title="Tell Definition & Meaning - Merriam-Webster",
        snippet="Definition of tell: to express in words.",
        source_category="web",
        provider="ddgs",
    )

    fake_discovery = MagicMock()
    fake_discovery.discover = AsyncMock(
        return_value=[accepted_candidate, rejected_candidate]
    )

    researcher_output = ResearcherOutput(
        findings=[
            FindingItem(
                category="policy",
                finding_text="G20 Summit 2026 leaders committed $45 billion for resilient supply chains.",
                confidence_level="high",
                source_url="https://www.g20.org/en/summit-2026/outcomes?utm_source=share",
            )
        ]
    )
    fake_provider = MagicMock()
    fake_provider.generate_structured = AsyncMock(
        return_value=LLMResponse(
            text="{}",
            provider="google",
            model_name="gemini-3.8-flash",
            input_tokens=100,
            output_tokens=50,
            latency_ms=120,
            parsed=researcher_output,
        )
    )

    mock_save_sources = MagicMock()
    mock_save_evals = MagicMock()

    monkeypatch.setattr(researcher_module, "SourceDiscoveryEngine", lambda **kwargs: fake_discovery)
    monkeypatch.setattr(researcher_module, "get_llm_provider", lambda: fake_provider)
    monkeypatch.setattr(researcher_module, "update_project_status", MagicMock())
    monkeypatch.setattr(researcher_module, "save_sources_and_findings", mock_save_sources)
    monkeypatch.setattr(researcher_module, "save_source_evaluations", mock_save_evals)
    monkeypatch.setattr(researcher_module, "log_agent_execution", MagicMock())
    monkeypatch.setattr(researcher_module, "persist_llm_usage", MagicMock())

    state: ResearchState = {
        "project_id": str(uuid.uuid4()),
        "user_id": str(uuid.uuid4()),
        "query": "G20 Summit 2026 outcomes",
        "depth": "standard",
        "plan": [
            {
                "task_id": str(uuid.uuid4()),
                "sub_question": "What economic commitments were made at G20 Summit 2026?",
                "search_query": "G20 Summit 2026 economic commitments",
                "agent_focus": "policy",
            }
        ],
    }

    updated = asyncio.run(researcher_module.researcher_node(state))

    # Only accepted source flows to state["sources"] and downstream save_sources_and_findings
    assert len(updated["sources"]) == 1
    assert updated["sources"][0]["canonical_url"] == "https://g20.org/en/summit-2026/outcomes"
    assert updated["sources"][0]["status"] == "accepted"
    assert 0.0 <= updated["sources"][0]["credibility_score"] <= 1.0
    assert "authority" in updated["sources"][0]["credibility"]

    assert len(updated["rejected_sources"]) == 1
    assert updated["rejected_sources"][0]["status"] == "rejected"
    assert updated["source_metrics"] == {
        "sources_discovered": 2,
        "sources_accepted": 1,
        "sources_rejected": 1,
    }

    event_types = [ev.get("type") for ev in updated["events"]]
    assert "sources_discovered" in event_types
    assert "sources_accepted" in event_types
    assert "sources_rejected" in event_types

    saved_sources_arg = mock_save_sources.call_args.kwargs["sources"]
    assert len(saved_sources_arg) == 1
    assert saved_sources_arg[0]["status"] == "accepted"

    saved_evals_arg = mock_save_evals.call_args.kwargs["evaluations"]
    assert len(saved_evals_arg) == 2

    # Emit sample accepted and rejected JSON for verification inspection
    with capsys.disabled():
        print("\nSAMPLE_ACCEPTED_SOURCE_JSON:", json.dumps(updated["sources"][0], indent=2))
        print("SAMPLE_REJECTED_SOURCE_JSON:", json.dumps(updated["rejected_sources"][0], indent=2))


def test_source_evaluations_endpoint_returns_accepted_and_rejected_audit() -> None:
    user_id = uuid.uuid4()
    project_id = uuid.uuid4()
    now = datetime.now(timezone.utc)

    fake_user = SimpleNamespace(id=user_id, email="researcher@synaphex.ai", is_active=True)
    fake_project = SimpleNamespace(id=project_id, user_id=user_id)

    eval_accepted = SimpleNamespace(
        id=uuid.uuid4(),
        url="https://g20.org/en/summit-2026",
        canonical_url="https://g20.org/en/summit-2026",
        title="G20 Summit 2026",
        domain="g20.org",
        snippet="Official summit declaration.",
        source_category="international_org",
        provider="tavily",
        published_at=now,
        author=None,
        publisher="G20",
        status="accepted",
        relevance_score=0.91,
        credibility_score=0.87,
        decision_reason="Accepted (international_org): matched query terms [g20, summit, 2026].",
        credibility_breakdown={"authority": {"score": 0.89, "rationale": "Multilateral org"}},
        evaluated_at=now,
    )
    eval_rejected = SimpleNamespace(
        id=uuid.uuid4(),
        url="https://www.merriam-webster.com/dictionary/tell",
        canonical_url="https://merriam-webster.com/dictionary/tell",
        title="Tell Definition & Meaning",
        domain="merriam-webster.com",
        snippet="The meaning of TELL is to relate in detail.",
        source_category="web",
        provider="ddgs",
        published_at=None,
        author=None,
        publisher="merriam-webster.com",
        status="rejected",
        relevance_score=0.0,
        credibility_score=None,
        decision_reason="Rejected dictionary/definition noise page (merriam-webster.com).",
        credibility_breakdown=None,
        evaluated_at=now,
    )

    mock_scalars = MagicMock()
    mock_scalars.all.return_value = [eval_accepted, eval_rejected]
    mock_db = MagicMock()
    mock_db.scalar.return_value = fake_project
    mock_db.scalars.return_value = mock_scalars

    app.dependency_overrides[get_current_user] = lambda: fake_user
    app.dependency_overrides[get_db] = lambda: mock_db
    try:
        client = TestClient(app)
        resp = client.get(f"/api/v1/projects/{project_id}/sources/evaluations")
        assert resp.status_code == 200
        body = resp.json()
        assert body["discovered_count"] == 2
        assert body["accepted_count"] == 1
        assert body["rejected_count"] == 1
        assert len(body["evaluations"]) == 2

        resp_rej = client.get(f"/api/v1/projects/{project_id}/sources/evaluations?status=rejected")
        assert resp_rej.status_code == 200
        rej_body = resp_rej.json()
        assert rej_body["discovered_count"] == 2
        assert len(rej_body["evaluations"]) == 1
        assert rej_body["evaluations"][0]["status"] == "rejected"
    finally:
        app.dependency_overrides.clear()
