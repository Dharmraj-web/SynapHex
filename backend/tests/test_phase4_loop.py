import time

from app.agents.graph import should_revise
from app.services.research.gap_detector import GapDetector, check_guardrails


def test_gap_detector_flags_missing_quantitative_policy_and_academic_perspectives() -> None:
    detector = GapDetector()
    report = detector.analyze(
        query="AI regulation policy and scientific compute benchmarks 2026",
        sources=[
            {
                "url": "https://blog.example.com/ai-thoughts",
                "source_category": "tech_blog",
            }
        ],
        findings=[
            {
                "finding_text": "Many developers are discussing AI governance approaches.",
            }
        ],
        verified_claims=[],
        contradictions=[],
    )
    assert report.has_critical_gaps is True
    assert len(report.critical_gaps) >= 3
    assert len(report.follow_up_tasks) >= 1
    assert report.coverage_score < 1.0


def test_hard_guardrails_enforce_iterations_time_tokens_and_api_calls() -> None:
    # 1. Max iterations reached
    ok, reason = check_guardrails({"review_iteration": 2, "max_review_loops": 2})
    assert ok is False
    assert "max_iterations" in reason

    # 2. Max execution seconds exceeded
    ok, reason = check_guardrails(
        {
            "review_iteration": 0,
            "max_review_loops": 2,
            "max_execution_seconds": 5,
            "budget_state": {"started_at_monotonic": time.monotonic() - 10},
        }
    )
    assert ok is False
    assert "max_execution_seconds" in reason

    # 3. Token budget reached
    ok, reason = check_guardrails(
        {
            "review_iteration": 0,
            "max_review_loops": 2,
            "token_budget": 1000,
            "budget_state": {"tokens_used": 1000},
        }
    )
    assert ok is False
    assert "token_budget" in reason

    # 4. API call limit reached
    ok, reason = check_guardrails(
        {
            "review_iteration": 0,
            "max_review_loops": 2,
            "api_call_limit": 10,
            "budget_state": {"api_calls_used": 10},
        }
    )
    assert ok is False
    assert "api_call_limit" in reason

    # 5. should_revise stops loop when token budget exhausted
    route = should_revise(
        {
            "review": {"approved": False},
            "review_iteration": 0,
            "max_review_loops": 3,
            "token_budget": 500,
            "budget_state": {"tokens_used": 600},
        }
    )
    assert route == "write"
