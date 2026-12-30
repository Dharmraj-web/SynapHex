from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import uuid

import pytest

from app.core.config import Settings
from app.core.rate_limiter import extract_client_ip
from app.core.runtime_state import consume_stream_ticket, issue_stream_ticket
from app.models.research import GeneratedReport
from app.services.export import render_report_pdf
from app.services.rag.extractor import MAX_EXTRACTED_CHARS, extract_text_from_path
from app.services.research.url_utils import normalize_url, resolve_search_url
from app.services.research.web_search import WebResearchEngine


def test_resolve_and_normalize_rejects_relative_duckduckgo_paths() -> None:
    assert resolve_search_url("/go/v1/AWFYyVhXYZ") == ""
    assert normalize_url("/go/v1/AWFYyVhXYZ") == ""

    ddg_redirect = "https://duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fev-costs%3Futm_source%3Dddg"
    resolved = resolve_search_url(ddg_redirect)
    assert resolved == "https://example.org/ev-costs?utm_source=ddg"
    assert normalize_url(resolved) == "https://example.org/ev-costs"

    engine = WebResearchEngine()
    converted = engine._convert_raw_results(
        [
            {"title": "Bad relative", "url": "/go/v1/abc", "snippet": "Relative"},
            {"title": "Valid", "url": "https://iea.org/reports/ev", "snippet": "Global EV outlook"},
        ]
    )
    assert len(converted) == 1
    assert converted[0].url == "https://iea.org/reports/ev"


def test_render_report_pdf_supports_hindi_devanagari_unicode() -> None:
    report = GeneratedReport(
        id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        version=1,
        executive_summary="भारत में कृत्रिम बुद्धिमत्ता का भविष्य 2030 तक तेज़ी से विकसित होगा।",
        full_markdown="",
        structured_sections={
            "introduction": "यह विश्लेषण प्रमाण-आधारित स्रोतों पर आधारित है।",
            "methodology": "Multi-agent verification in EN and हिन्दी.",
            "findings": "2025 में बैटरी पैक की कीमतें कम हुईं।",
            "data_analysis": "तुलनात्मक आँकड़े।",
            "opportunities": "नए अनुसंधान अवसर।",
            "challenges": "बुनियादी ढाँचा चुनौतियाँ।",
            "conclusion": "संतुलित नीति आवश्यक है।",
        },
        citations=[],
        created_at=datetime.now(timezone.utc),
    )

    pdf_bytes = render_report_pdf("भारत में AI का भविष्य", report)
    assert pdf_bytes.startswith(b"%PDF")
    assert len(pdf_bytes) > 1000


def test_production_jwt_secret_validation_and_proxy_ip_extraction() -> None:
    prod_insecure = Settings(
        ENVIRONMENT="production",
        JWT_SECRET_KEY="change-this-to-a-long-random-secret-key",
    )
    with pytest.raises(RuntimeError, match="Insecure JWT_SECRET_KEY"):
        prod_insecure.validate_security_settings()

    prod_secure = Settings(
        ENVIRONMENT="production",
        JWT_SECRET_KEY="a" * 40,
    )
    prod_secure.validate_security_settings()

    fake_req = SimpleNamespace(
        headers={"x-forwarded-for": "203.0.113.42, 10.0.0.1"},
        client=SimpleNamespace(host="127.0.0.1"),
    )
    assert extract_client_ip(fake_req) == "203.0.113.42"  # type: ignore[arg-type]


def test_stream_tickets_are_single_use_and_project_scoped() -> None:
    ticket = issue_stream_ticket("user-1", "proj-1", ttl_seconds=30.0)
    assert consume_stream_ticket(ticket, "proj-other") is None

    ticket2 = issue_stream_ticket("user-1", "proj-1", ttl_seconds=30.0)
    assert consume_stream_ticket(ticket2, "proj-1") == "user-1"
    # Second consumption fails (single-use)
    assert consume_stream_ticket(ticket2, "proj-1") is None


def test_extract_text_from_path_caps_large_txt(tmp_path: Path) -> None:
    big_file = tmp_path / "big.txt"
    big_file.write_text("A" * (MAX_EXTRACTED_CHARS + 5000), encoding="utf-8")
    extracted = extract_text_from_path("big.txt", str(big_file))
    assert len(extracted) == MAX_EXTRACTED_CHARS
