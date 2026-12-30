from pathlib import Path

from fpdf import FPDF

from app.models.research import GeneratedReport

_FONTS_DIR = Path(__file__).resolve().parent / "fonts"
_NOTO_REGULAR = _FONTS_DIR / "NotoSans-Regular.ttf"
_NOTO_BOLD = _FONTS_DIR / "NotoSans-Bold.ttf"
_NOTO_DEVANAGARI = _FONTS_DIR / "NotoSansDevanagari-Regular.ttf"

_SECTION_ORDER = [
    ("metadata", "Report Metadata"),
    ("objectives", "1. Research Objectives"),
    ("questions", "2. Research Questions"),
    ("introduction", "3. Introduction"),
    ("background", "4. Background"),
    ("methodology", "5. Methodology"),
    ("findings", "6. Detailed Findings"),
    ("evidence_based_analysis", "7. Evidence-Based Analysis"),
    ("data_analysis", "8. Statistical & Data Analysis"),
    ("comparative_analysis", "9. Comparative Analysis"),
    ("contradictory_evidence", "10. Contradictory Findings"),
    ("stakeholder_perspectives", "11. Stakeholder Perspectives"),
    ("opportunities", "12. Opportunities"),
    ("challenges", "13. Risks & Challenges"),
    ("implications", "14. Future Implications"),
    ("conclusion", "15. Final Conclusion & Confidence Assessment"),
    ("limitations", "16. Limitations"),
    ("research_gaps", "17. Research Gaps & Coverage Matrix"),
    ("appendix", "18. Appendix"),
]

_UNICODE_REPLACEMENTS = str.maketrans(
    {
        "\u2014": "--",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "*",
        "\u2026": "...",
        "\u00a0": " ",
        "\u2212": "-",
    }
)


def _configure_fonts(pdf: FPDF) -> tuple[str, str, bool]:
    """Register bundled Unicode + Devanagari TTF fonts when available."""
    if _NOTO_REGULAR.exists():
        pdf.add_font("NotoSans", style="", fname=str(_NOTO_REGULAR))
        if _NOTO_BOLD.exists():
            pdf.add_font("NotoSans", style="B", fname=str(_NOTO_BOLD))
        else:
            pdf.add_font("NotoSans", style="B", fname=str(_NOTO_REGULAR))

        if _NOTO_DEVANAGARI.exists():
            pdf.add_font("NotoSansDevanagari", style="", fname=str(_NOTO_DEVANAGARI))
            pdf.set_fallback_fonts(["NotoSansDevanagari"])
        return "NotoSans", "NotoSans", True

    return "Helvetica", "Courier", False


def _sanitize_pdf_text(text: str | None, *, unicode_enabled: bool = False) -> str:
    """Clean control characters while preserving Unicode (including Devanagari) when TTF fonts are loaded."""
    if not text:
        return ""
    if unicode_enabled:
        return text.replace("\u00a0", " ").replace("\r\n", "\n").replace("\x00", "")
    replaced = text.translate(_UNICODE_REPLACEMENTS)
    return replaced.encode("latin-1", errors="replace").decode("latin-1")


def render_report_pdf(project_title: str, report: GeneratedReport) -> bytes:
    """Render a GeneratedReport SQLAlchemy model into formatted Unicode PDF bytes."""
    pdf = FPDF()
    pdf.set_margins(left=16, top=16, right=16)
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.add_page()

    body_font, mono_font, unicode_enabled = _configure_fonts(pdf)
    clean = lambda value: _sanitize_pdf_text(value, unicode_enabled=unicode_enabled)

    # Synaphex Header
    pdf.set_font(body_font, style="B", size=10)
    pdf.set_text_color(91, 33, 182)
    pdf.cell(
        0,
        6,
        "SYNAPHEX -- AUTONOMOUS MULTI-AGENT RESEARCH INTELLIGENCE",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(2)

    # Project Title
    pdf.set_font(body_font, style="B", size=18)
    pdf.set_text_color(17, 24, 39)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(0, 8, clean(project_title or "Synaphex Research Report"))
    pdf.ln(2)

    # Version & Date Metadata
    created_str = (
        report.created_at.strftime("%Y-%m-%d %H:%M UTC")
        if report.created_at is not None
        else "N/A"
    )
    pdf.set_font(body_font, size=10)
    pdf.set_text_color(75, 85, 99)
    pdf.cell(
        0,
        6,
        clean(f"Report Version: v{report.version}   |   Generated: {created_str}"),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.set_draw_color(203, 213, 225)
    pdf.line(pdf.l_margin, pdf.get_y() + 2, pdf.w - pdf.r_margin, pdf.get_y() + 2)
    pdf.ln(7)

    # Executive Summary
    pdf.set_font(body_font, style="B", size=13)
    pdf.set_text_color(17, 24, 39)
    pdf.cell(0, 7, "Executive Summary", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    pdf.set_font(body_font, size=10.5)
    pdf.set_text_color(45, 55, 72)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(0, 5.8, clean(report.executive_summary))
    pdf.ln(5)

    # Structured Sections
    sections = (
        report.structured_sections
        if isinstance(report.structured_sections, dict)
        else {}
    )
    for key, heading in _SECTION_ORDER:
        body = str(sections.get(key) or "").strip()
        if not body:
            continue
        pdf.set_font(body_font, style="B", size=12.5)
        pdf.set_text_color(17, 24, 39)
        pdf.cell(0, 7, clean(heading), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)

        pdf.set_font(body_font, size=10.5)
        pdf.set_text_color(45, 55, 72)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(0, 5.8, clean(body))
        pdf.ln(5)

    # Numbered References with Publication Date, Credibility Score, and Clickable URL
    citations = report.citations if isinstance(report.citations, list) else []
    if citations:
        pdf.set_font(body_font, style="B", size=12.5)
        pdf.set_text_color(17, 24, 39)
        pdf.cell(0, 7, "References", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1.5)

        for idx, item in enumerate(citations, start=1):
            if not isinstance(item, dict):
                continue
            title = clean(str(item.get("title") or "Untitled Source"))
            url = clean(str(item.get("url") or ""))
            domain = clean(str(item.get("domain") or ""))
            pub_date = clean(str(item.get("published_date") or "")[:10])
            score_100 = item.get("credibility_score_100")
            tier = clean(str(item.get("credibility_tier") or ""))
            if score_100 is None and item.get("credibility_score") is not None:
                score_100 = int(round(float(item["credibility_score"]) * 100))

            meta_parts = []
            if domain:
                meta_parts.append(domain)
            if pub_date:
                meta_parts.append(f"Published: {pub_date}")
            if score_100 is not None:
                meta_parts.append(f"Credibility: {score_100}/100" + (f" ({tier})" if tier else ""))

            label = f"[{idx}] {title}" + (f" ({' | '.join(meta_parts)})" if meta_parts else "")

            pdf.set_font(body_font, style="B", size=9.5)
            pdf.set_text_color(17, 24, 39)
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(0, 5, label)

            if url:
                pdf.set_font(mono_font, size=8.5)
                pdf.set_text_color(91, 33, 182)
                pdf.set_x(pdf.l_margin)
                link_target = url if url.startswith(("http://", "https://")) else ""
                pdf.multi_cell(0, 4.5, url, link=link_target)
            pdf.ln(2)

    return bytes(pdf.output())
