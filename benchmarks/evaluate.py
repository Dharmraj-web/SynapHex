"""Automated 30-question benchmark evaluation runner for Synaphex 2.0.

Runs cleanly on mocked/cached fixtures for CI without burning live API quotas.
"""
import json
from pathlib import Path
import sys
import time
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.agents.quality_evaluator import QualityEvaluatorAgent
from app.services.export import CitationValidator
from app.services.research import (
    DiscoveredSource,
    SourceCredibilityEngine,
    SourceRelevanceEngine,
)
from app.services.research.evidence import (
    ClaimExtractionEngine,
    ContradictionAnalyzer,
    CrossSourceVerifier,
)

DATASET_PATH = Path(__file__).resolve().parent / "dataset.json"


def load_benchmark_dataset(path: Path = DATASET_PATH) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


def _build_fixture_candidates(item: dict[str, Any]) -> list[DiscoveredSource]:
    """Build deterministic realistic fixtures (accepted + noise + optional contradiction) per item."""
    query = item["query"]
    topics = item.get("expected_topics") or []
    topic_str = " ".join(topics)
    q_id = item["id"]
    cat = item["category"]

    primary_cat = (
        "academic"
        if cat == "academic"
        else ("international_org" if cat in {"current_affairs", "politics_ir"} else "research")
    )

    candidates = [
        DiscoveredSource(
            url=f"https://www.merriam-webster.com/dictionary/{topics[0] if topics else 'term'}",
            title=f"{topics[0].title() if topics else 'Term'} Definition & Meaning - Merriam-Webster",
            snippet="Dictionary definition and word origin.",
            provider="ddgs",
        ),
        DiscoveredSource(
            url=f"https://primary.synaphex-bench.org/{q_id}/report?utm_source=bench",
            title=f"{query} — Primary Research Benchmark 2026",
            snippet=f"Primary 2026 empirical analysis on {topic_str} showing 34% efficiency gain.",
            content=(
                f"In 2026, primary research on {query} ({topic_str}) demonstrated a 34% improvement "
                f"across 18 benchmark evaluations with $12 billion in committed capital."
            ),
            source_category=primary_cat,
            published_date="2026-08-15",
            author="Dr. A. Verma",
            publisher="Global Research Institute",
            provider="tavily",
        ),
        DiscoveredSource(
            url=f"https://www.reuters.com/analysis/{q_id}-2026/",
            title=f"Independent Review: {query}",
            snippet=f"Independent 2026 reporting on {topic_str} corroborating 34% gains.",
            content=(
                f"Independent reporting confirms {query} ({topic_str}) reached 34% improvement in 2026, "
                f"though regional deployment timelines vary across markets."
            ),
            source_category="news",
            published_date="2026-09-10",
            author="M. Vance",
            publisher="Reuters",
            provider="exa",
        ),
    ]

    if item.get("has_contradiction_test"):
        candidates.append(
            DiscoveredSource(
                url=f"https://archive.synaphex-bench.org/{q_id}/2025-study",
                title=f"2025 Comparative Study on {query}",
                snippet=f"2025 data on {topic_str} reported 12% cost delta.",
                content=(
                    f"A 2025 study on {query} ({topic_str}) reported only 12% improvement and "
                    f"concluded adoption would not accelerate before 2029."
                ),
                source_category="academic",
                published_date="2025-05-01",
                author="K. Lin",
                publisher="Journal of Applied Systems",
                provider="semantic_scholar",
            )
        )
    return candidates


def run_benchmark_evaluation(dataset: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Evaluate all 30 questions against the Phase 1–6 engines and compute 10 benchmark metrics."""
    items = dataset if dataset is not None else load_benchmark_dataset()
    relevance_engine = SourceRelevanceEngine()
    credibility_engine = SourceCredibilityEngine()
    claim_extractor = ClaimExtractionEngine()
    verifier = CrossSourceVerifier()
    contradiction_analyzer = ContradictionAnalyzer()
    citation_validator = CitationValidator()
    quality_evaluator = QualityEvaluatorAgent()

    rel_scores: list[float] = []
    diversities: list[float] = []
    citation_correct_rates: list[float] = []
    factual_accuracies: list[float] = []
    completeness_scores: list[float] = []
    contradiction_hits: list[float] = []
    hallucination_rates: list[float] = []
    successes = 0
    latencies_ms: list[float] = []
    estimated_tokens = 0

    for item in items:
        t0 = time.perf_counter()
        try:
            candidates = _build_fixture_candidates(item)
            rel_res = relevance_engine.evaluate(candidates, query=item["query"])
            credible = credibility_engine.evaluate(rel_res.accepted, query=item["query"])

            # Ensure dictionary noise was rejected
            noise_rejected = any("merriam-webster.com" in r.url for r in rel_res.rejected)
            accepted_dicts = [
                {
                    **c.model_dump(mode="json"),
                    "raw_content": c.content,
                }
                for c in credible
            ]
            extracted = claim_extractor.extract_from_sources(accepted_dicts)
            verified = verifier.verify_claims(extracted, accepted_dicts, query=item["query"])
            contradictions = contradiction_analyzer.detect(verified)

            citations = [
                {
                    "id": f"src-{idx + 1}",
                    "title": s["title"],
                    "url": s["url"],
                    "domain": s["domain"],
                    "source_category": s["source_category"],
                    "credibility_score": s["credibility_score"],
                    "provider": s["provider"],
                }
                for idx, s in enumerate(accepted_dicts)
            ]
            report = {
                "executive_summary": f"Synthesis of {item['query']} citing [1] and [2].",
                "structured_sections": {
                    "introduction": f"Overview of {item['query']}.",
                    "methodology": "Multi-source discovery, verification, and contradiction analysis.",
                    "findings": "34% improvement confirmed across independent 2026 sources.",
                    "data_analysis": "Quantitative benchmarks indicate strong 2026 momentum.",
                    "contradictory_evidence": (
                        "Earlier 2025 estimates diverged due to different measurement dates."
                        if contradictions
                        else ""
                    ),
                    "opportunities": "Broad industry adoption.",
                    "challenges": "Deployment bottlenecks.",
                    "conclusion": "Evidence supports measured progress.",
                },
                "citations": citations,
            }
            cit_report = citation_validator.validate(
                sections=report["structured_sections"],
                citations=citations,
                accepted_sources=accepted_dicts,
            )
            q_eval = quality_evaluator.evaluate(
                report=report,
                sources=accepted_dicts,
                verified_claims=[v.model_dump() for v in verified],
                analysis={
                    "key_trends": ["Efficiency"],
                    "data_analysis": "Strong",
                    "opportunities": ["Scale"],
                    "challenges": ["Cost"],
                },
                contradictions=[c.model_dump() for c in contradictions],
                plan=[{"sub_question": item["query"]}],
                review={"coverage_score": 0.92},
                agent_traces=[{"agent_name": "Benchmark", "status": "completed"}],
            )

            avg_rel = sum(c.relevance_score for c in credible) / max(1, len(credible))
            rel_scores.append(avg_rel if noise_rejected else avg_rel * 0.5)
            distinct_cats = len({c.source_category for c in credible})
            diversities.append(min(1.0, distinct_cats / 2.0))
            citation_correct_rates.append(1.0 if cit_report.valid else 0.0)
            supported = sum(
                1 for v in verified if v.verification_label in {"verified", "partially_verified"}
            )
            factual_accuracies.append(supported / max(1, len(verified)))
            completeness_scores.append(q_eval.overall_score / 100.0)
            if item.get("has_contradiction_test"):
                contradiction_hits.append(1.0 if len(contradictions) >= 1 else 0.0)
            hallucination_rates.append(len(cit_report.removed_unaccepted_urls) / max(1, len(citations)))
            successes += 1
            estimated_tokens += 850
        except Exception:
            hallucination_rates.append(1.0)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    total = max(1, len(items))
    return {
        "total_questions": len(items),
        "source_relevance": round(sum(rel_scores) / max(1, len(rel_scores)), 4),
        "source_diversity": round(sum(diversities) / max(1, len(diversities)), 4),
        "citation_correctness": round(sum(citation_correct_rates) / max(1, len(citation_correct_rates)), 4),
        "factual_accuracy": round(sum(factual_accuracies) / max(1, len(factual_accuracies)), 4),
        "completeness": round(sum(completeness_scores) / max(1, len(completeness_scores)), 4),
        "contradiction_detection": round(sum(contradiction_hits) / max(1, len(contradiction_hits)), 4),
        "hallucination_rate": round(sum(hallucination_rates) / max(1, len(hallucination_rates)), 4),
        "execution_reliability": round(successes / total, 4),
        "avg_latency_ms": round(sum(latencies_ms) / max(1, len(latencies_ms)), 3),
        "estimated_total_tokens": estimated_tokens,
    }


if __name__ == "__main__":
    summary = run_benchmark_evaluation()
    print(json.dumps(summary, indent=2))
