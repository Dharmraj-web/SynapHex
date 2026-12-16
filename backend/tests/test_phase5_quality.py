from app.agents.quality_evaluator import QualityEvaluatorAgent


def test_quality_evaluator_publish_gate_and_criteria_weights() -> None:
    evaluator = QualityEvaluatorAgent()
    result = evaluator.evaluate(
        report={
            "executive_summary": "A comprehensive analysis grounded in multi-source evidence on India's AI compute roadmap.",
            "structured_sections": {
                "introduction": "Introduces the national compute trajectory and key stakeholders.",
                "methodology": "Multi-agent discovery, source credibility scoring, and cross-source verification.",
                "findings": "Clusters expanded to 18,400 GPUs in 2026 across regional centers.",
                "data_analysis": "Cost reductions averaged 40% across participating labs.",
                "opportunities": "Indic foundation models and sovereign inference capacity.",
                "challenges": "Grid capacity and semiconductor lead times remain constraints.",
                "conclusion": "Sustained infrastructure investment supports 2030 targets.",
            },
            "citations": [
                {
                    "id": "src-1",
                    "title": "IndiaAI Mission",
                    "url": "https://indiaai.gov.in/mission",
                    "domain": "indiaai.gov.in",
                },
                {
                    "id": "src-2",
                    "title": "Reuters Compute Report",
                    "url": "https://reuters.com/tech/india-ai-compute",
                    "domain": "reuters.com",
                },
            ],
        },
        sources=[
            {"url": "https://indiaai.gov.in/mission", "credibility_score": 0.92, "status": "accepted"},
            {"url": "https://reuters.com/tech/india-ai-compute", "credibility_score": 0.88, "status": "accepted"},
        ],
        verified_claims=[
            {"claim_text": "Clusters reached 18,400 GPUs.", "verification_label": "verified"},
            {"claim_text": "Costs fell 40%.", "verification_label": "verified"},
        ],
        analysis={
            "key_trends": ["Sovereign GPUs", "Lower inference cost"],
            "data_analysis": "Strong growth in public clusters.",
            "opportunities": ["Indic LLMs"],
            "challenges": ["Power grid bottlenecks"],
        },
        contradictions=[],
        plan=[{"sub_question": "Compute roadmap?"}],
        review={"coverage_score": 0.95},
        agent_traces=[{"agent_name": "Research Planner", "status": "completed"}],
    )

    assert sum(c.weight_percent for c in result.criteria_breakdown) == 100
    assert result.overall_score >= 90.0
    assert result.quality_gate == "Publish"
    assert result.hard_fail is False
    assert result.passed is True


def test_quality_evaluator_hard_fail_overrides_score_on_fabricated_url() -> None:
    evaluator = QualityEvaluatorAgent()
    result = evaluator.evaluate(
        report={
            "executive_summary": "Detailed summary citing https://fabricated.example.com/fake-report.",
            "structured_sections": {
                "introduction": "Intro text.",
                "methodology": "Methodology text.",
                "findings": "Findings text.",
                "data_analysis": "Analysis text.",
                "opportunities": "Opp text.",
                "challenges": "Challenge text.",
                "conclusion": "Conclusion text.",
            },
            "citations": [
                {"id": "src-1", "title": "Real", "url": "https://indiaai.gov.in/mission", "domain": "indiaai.gov.in"}
            ],
        },
        sources=[
            {"url": "https://indiaai.gov.in/mission", "credibility_score": 0.95, "status": "accepted"},
        ],
        verified_claims=[
            {"claim_text": "Claim 1", "verification_label": "verified"},
        ],
        analysis={"key_trends": ["T1"], "data_analysis": "D1", "opportunities": ["O1"], "challenges": ["C1"]},
        contradictions=[],
        plan=[],
        review={"coverage_score": 0.95},
        agent_traces=[{"agent_name": "Planner", "status": "completed"}],
    )

    assert result.hard_fail is True
    assert result.passed is False
    assert "Hard Fail" in result.quality_gate
    assert any("fabricated" in r.lower() or "unaccepted" in r.lower() for r in result.hard_fail_reasons)
