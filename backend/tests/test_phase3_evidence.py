from datetime import datetime, timezone

from app.services.research.evidence import (
    ClaimExtractionEngine,
    ContradictionAnalyzer,
    CrossSourceVerifier,
)


def test_claim_extraction_captures_entity_metric_timeframe_and_passage() -> None:
    extractor = ClaimExtractionEngine()
    sources = [
        {
            "id": "src-1",
            "url": "https://indiaai.gov.in/mission",
            "raw_content": (
                "<untrusted_web_content source=\"https://indiaai.gov.in/mission\">\n"
                "IndiaAI Mission deployed 18,400 GPUs across national clusters in 2026. "
                "Training costs dropped by 40% for domestic startups.\n"
                "</untrusted_web_content>"
            ),
        }
    ]
    claims = extractor.extract_from_sources(sources)
    assert len(claims) >= 2
    first = claims[0]
    assert first.claim_id
    assert first.entity == "IndiaAI Mission"
    assert "18,400 GPUs" in first.metric_value
    assert first.timeframe == "2026"
    assert first.source_url == "https://indiaai.gov.in/mission"
    assert "18,400 GPUs" in first.supporting_passage


def test_cross_source_verifier_assigns_verified_conflicting_and_outdated() -> None:
    extractor = ClaimExtractionEngine()
    verifier = CrossSourceVerifier(reference_date=datetime(2026, 12, 16, tzinfo=timezone.utc))

    sources = [
        {
            "id": "src-1",
            "url": "https://g20.org/2026",
            "credibility_score": 0.90,
            "published_date": "2026-11-18",
            "raw_content": "G20 Summit 2026 allocated $45 billion for global climate infrastructure.",
        },
        {
            "id": "src-2",
            "url": "https://reuters.com/g20-2026",
            "credibility_score": 0.85,
            "published_date": "2026-11-19",
            "raw_content": "G20 Summit 2026 allocated $45 billion for global climate infrastructure according to delegates.",
        },
        {
            "id": "src-old",
            "url": "https://archive.example.org/g20-2019",
            "credibility_score": 0.70,
            "published_date": "2019-06-29",
            "raw_content": "Osaka Summit in 2019 pledged $10 billion for marine plastic initiatives.",
        },
    ]

    extracted = extractor.extract_from_sources(sources)
    verified = verifier.verify_claims(extracted, sources, query="G20 Summit 2026 climate finance")
    by_url = {c.source_url: c for c in verified}

    assert by_url["https://g20.org/2026"].verification_label == "verified"
    assert len(by_url["https://g20.org/2026"].supporting_source_ids) >= 2
    assert by_url["https://archive.example.org/g20-2019"].verification_label == "outdated"


def test_contradiction_analyzer_detects_divergent_metrics_and_preserves_both_sides() -> None:
    extractor = ClaimExtractionEngine()
    verifier = CrossSourceVerifier(reference_date=datetime(2026, 12, 16, tzinfo=timezone.utc))
    analyzer = ContradictionAnalyzer()

    sources = [
        {
            "id": "src-a",
            "url": "https://oem.example.com/2026",
            "credibility_score": 0.78,
            "published_date": "2026-08-01",
            "raw_content": "ApexEV announced solid-state battery cost reached $95 per kWh in 2026.",
        },
        {
            "id": "src-b",
            "url": "https://analyst.example.org/2025",
            "credibility_score": 0.88,
            "published_date": "2025-11-01",
            "raw_content": "ApexEV solid-state battery cost averaged $180 per kWh in 2025 pilot lines.",
        },
    ]
    extracted = extractor.extract_from_sources(sources)
    verified = verifier.verify_claims(extracted, sources, query="ApexEV battery cost 2026")
    contradictions = analyzer.detect(verified)

    assert len(contradictions) == 1
    assert contradictions[0].conflict_reason == "different_dates"
    assert contradictions[0].source_a_url != contradictions[0].source_b_url
    assert "$95" in contradictions[0].claim_a
    assert "$180" in contradictions[0].claim_b
