from datetime import datetime, timezone
from io import BytesIO
import uuid

from docx import Document as DocxDocument

from app.models.research import GeneratedReport
from app.services.export import CitationValidator, render_report_docx, render_report_pdf


def test_citation_validator_filters_unaccepted_urls_and_attaches_passages() -> None:
    validator = CitationValidator()
    report = validator.validate(
        sections={
            "executive_summary": "Summary referencing [1] and [5].",
            "findings": "Findings body.",
        },
        citations=[
            {"id": "src-1", "title": "G20 Declaration", "url": "https://g20.org/2026", "domain": "g20.org"},
            {"id": "src-fake", "title": "Hallucinated", "url": "https://fake.example.com/nope", "domain": "fake.example.com"},
        ],
        accepted_sources=[
            {
                "id": "src-1",
                "url": "https://g20.org/2026",
                "title": "G20 Declaration",
                "domain": "g20.org",
                "status": "accepted",
                "source_category": "international_org",
                "credibility_score": 0.91,
                "provider": "tavily",
                "snippet": "Official G20 2026 commitments.",
            }
        ],
        verified_claims=[
            {
                "supporting_url": "https://g20.org/2026",
                "supporting_passage": "Leaders adopted a $45B framework in 2026.",
            }
        ],
    )

    assert report.valid is False
    assert len(report.validated_citations) == 1
    assert report.validated_citations[0]["url"] == "https://g20.org/2026"
    assert "45B" in report.validated_citations[0]["supporting_passage"]
    assert "https://fake.example.com/nope" in report.removed_unaccepted_urls
    assert 5 in report.out_of_range_markers


def test_render_report_docx_and_pdf_with_dynamic_taxonomy_sections() -> None:
    report = GeneratedReport(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        version=1,
        executive_summary="Executive overview of solid-state battery economics.",
        full_markdown="",
        structured_sections={
            "metadata": "Mode: deep | Accepted Sources: 4",
            "objectives": "Compare LFP and solid-state cost curves.",
            "questions": "- What is the $/kWh gap?",
            "introduction": "Introduction text.",
            "methodology": "Multi-agent discovery and verification.",
            "findings": "Solid-state cells show higher density.",
            "data_analysis": "Cost parity projected around 2030.",
            "contradictory_evidence": "OEM vs analyst volume timelines differ.",
            "opportunities": "Long-range premium EVs.",
            "challenges": "Yield and sulfide electrolyte handling.",
            "conclusion": "Gradual adoption through 2032.",
            "research_gaps": "- Limited commercial warranty data.",
        },
        citations=[
            {
                "id": "src-1",
                "title": "Battery Research Paper",
                "url": "https://arxiv.org/abs/2605.00111",
                "domain": "arxiv.org",
            }
        ],
        created_at=datetime.now(timezone.utc),
    )

    docx_bytes = render_report_docx("Battery Economics 2026", report)
    assert isinstance(docx_bytes, bytes)
    assert len(docx_bytes) > 1000
    parsed = DocxDocument(BytesIO(docx_bytes))
    full_text = "\n".join(p.text for p in parsed.paragraphs)
    assert "Battery Economics 2026" in full_text
    assert "Contradictory Evidence" in full_text
    assert "Battery Research Paper" in full_text

    pdf_bytes = render_report_pdf("Battery Economics 2026", report)
    assert pdf_bytes.startswith(b"%PDF")
