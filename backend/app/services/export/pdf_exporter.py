from fpdf import FPDF

from app.models.research import GeneratedReport

_SECTION_ORDER = [
    ("metadata", "Report Metadata"),
    ("objectives", "1. Objectives"),
    ("questions", "2. Research Questions"),
    ("introduction", "3. Introduction"),
    ("background", "4. Background"),
    ("methodology", "5. Methodology"),
    ("findings", "6. Detailed Findings"),
    ("data_analysis", "7. Statistical & Data Analysis"),
    ("comparative_analysis", "8. Comparative Analysis"),
    ("contradictory_evidence", "9. Contradictory Evidence"),
    ("stakeholder_perspectives", "10. Stakeholder Perspectives"),
    ("opportunities", "11. Opportunities"),
    ("challenges", "12. Risks & Challenges"),
    ("implications", "13. Implications"),
    ("conclusion", "14. Key Conclusions"),
    ("limitations", "15. Limitations"),
    ("research_gaps", "16. Research Gaps"),
    ("appendix", "17. Appendix"),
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


def _sanitize_pdf_text(text: str | None) -> str:
    """Convert arbitrary Unicode text safely into Latin-1 for core PDF fonts."""
    if not text:
        return ""
    replaced = text.translate(_UNICODE_REPLACEMENTS)
    return replaced.encode("latin-1", errors="replace").decode("latin-1")


def render_report_pdf(project_title: str, report: GeneratedReport) -> bytes:
    """Render a GeneratedReport SQLAlchemy model into formatted PDF bytes."""
    pdf = FPDF()
    pdf.set_margins(left=16, top=16, right=16)
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.add_page()

    # Synaphex Header
    pdf.set_font("Helvetica", style="B", size=10)
    pdf.set_text_color(59, 91, 219)
    pdf.cell(
        0,
        6,
        "SYNAPHEX -- AUTONOMOUS MULTI-AGENT RESEARCH INTELLIGENCE",
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(2)

    # Project Title
    pdf.set_font("Helvetica", style="B", size=18)
    pdf.set_text_color(26, 32, 44)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(0, 8, _sanitize_pdf_text(project_title or "Synaphex Research Report"))
    pdf.ln(2)

    # Version & Date Metadata
    created_str = (
        report.created_at.strftime("%Y-%m-%d %H:%M UTC")
        if report.created_at is not None
        else "N/A"
    )
    pdf.set_font("Helvetica", size=10)
    pdf.set_text_color(74, 85, 104)
    pdf.cell(
        0,
        6,
        _sanitize_pdf_text(f"Report Version: v{report.version}   |   Generated: {created_str}"),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.set_draw_color(203, 213, 225)
    pdf.line(pdf.l_margin, pdf.get_y() + 2, pdf.w - pdf.r_margin, pdf.get_y() + 2)
    pdf.ln(7)

    # Executive Summary
    pdf.set_font("Helvetica", style="B", size=13)
    pdf.set_text_color(26, 32, 44)
    pdf.cell(0, 7, "Executive Summary", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)
    pdf.set_font("Helvetica", size=10.5)
    pdf.set_text_color(45, 55, 72)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(0, 5.8, _sanitize_pdf_text(report.executive_summary))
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
        pdf.set_font("Helvetica", style="B", size=12.5)
        pdf.set_text_color(26, 32, 44)
        pdf.cell(0, 7, _sanitize_pdf_text(heading), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)

        pdf.set_font("Helvetica", size=10.5)
        pdf.set_text_color(45, 55, 72)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(0, 5.8, _sanitize_pdf_text(body))
        pdf.ln(5)

    # Numbered References
    citations = report.citations if isinstance(report.citations, list) else []
    if citations:
        pdf.set_font("Helvetica", style="B", size=12.5)
        pdf.set_text_color(26, 32, 44)
        pdf.cell(0, 7, "References", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1.5)

        for idx, item in enumerate(citations, start=1):
            if not isinstance(item, dict):
                continue
            title = _sanitize_pdf_text(str(item.get("title") or "Untitled Source"))
            url = _sanitize_pdf_text(str(item.get("url") or ""))
            domain = _sanitize_pdf_text(str(item.get("domain") or ""))
            label = f"[{idx}] {title}" + (f" ({domain})" if domain else "")

            pdf.set_font("Helvetica", style="B", size=9.5)
            pdf.set_text_color(26, 32, 44)
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(0, 5, label)

            if url:
                pdf.set_font("Courier", size=8.5)
                pdf.set_text_color(59, 91, 219)
                pdf.set_x(pdf.l_margin)
                pdf.multi_cell(0, 4.5, url)
            pdf.ln(2)

    return bytes(pdf.output())
