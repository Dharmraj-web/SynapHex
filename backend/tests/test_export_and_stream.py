from datetime import datetime, timezone
import uuid

from fastapi.testclient import TestClient

from app.main import app
from app.models.research import GeneratedReport
from app.services.export import render_report_pdf


def test_render_report_pdf_returns_valid_pdf_with_unicode_sanitization() -> None:
    report = GeneratedReport(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        version=2,
        executive_summary="Synaphex delivers “verified” insights — with zero fabricated citations…",
        full_markdown="",
        structured_sections={
            "introduction": "Overview with smart ‘quotes’ and em—dashes.",
            "methodology": "Multi-agent retrieval & fact-checking.",
            "findings": "Key benchmark improvements across 2025–2030.",
            "data_analysis": "Throughput grew 3× year-over-year.",
            "opportunities": "Sovereign AI compute clusters.",
            "challenges": "Grid capacity constraints.",
            "conclusion": "Evidence-grounded planning succeeds.",
        },
        citations=[
            {
                "id": "src-1",
                "title": "IndiaAI Mission — Official Overview",
                "url": "https://indiaai.gov.in/mission",
                "domain": "indiaai.gov.in",
            }
        ],
        created_at=datetime.now(timezone.utc),
    )

    pdf_bytes = render_report_pdf("Future of AI in India — 2030", report)
    assert isinstance(pdf_bytes, bytes)
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 500


def test_project_stream_requires_authentication() -> None:
    client = TestClient(app)
    project_id = uuid.uuid4()
    response = client.get(f"/api/v1/projects/{project_id}/stream")
    assert response.status_code == 401
