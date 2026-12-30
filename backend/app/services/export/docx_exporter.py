from io import BytesIO

from docx import Document as DocxDocument
from docx.shared import Pt

from app.models.research import GeneratedReport

_DOCX_SECTION_ORDER = [
    ("metadata", "Report Metadata"),
    ("objectives", "Research Objectives"),
    ("questions", "Research Questions"),
    ("introduction", "Introduction"),
    ("background", "Background & Context"),
    ("methodology", "Methodology"),
    ("findings", "Detailed Findings"),
    ("evidence_based_analysis", "Evidence-Based Analysis"),
    ("data_analysis", "Statistical & Data Analysis"),
    ("comparative_analysis", "Comparative Analysis"),
    ("contradictory_evidence", "Contradictory Evidence"),
    ("stakeholder_perspectives", "Stakeholder Perspectives"),
    ("opportunities", "Opportunities"),
    ("challenges", "Risks & Challenges"),
    ("implications", "Future Implications"),
    ("conclusion", "Final Conclusion & Confidence Assessment"),
    ("limitations", "Limitations"),
    ("research_gaps", "Identified Research Gaps"),
    ("appendix", "Appendix"),
]


def render_report_docx(project_title: str, report: GeneratedReport) -> bytes:
    """Render a GeneratedReport SQLAlchemy model into formatted DOCX bytes."""
    doc = DocxDocument()

    header_para = doc.add_paragraph()
    header_run = header_para.add_run("SYNAPHEX -- AUTONOMOUS MULTI-AGENT RESEARCH INTELLIGENCE")
    header_run.bold = True
    header_run.font.size = Pt(9)

    doc.add_heading(project_title or "Synaphex Research Report", level=0)

    created_str = (
        report.created_at.strftime("%Y-%m-%d %H:%M UTC")
        if report.created_at is not None
        else "N/A"
    )
    meta_para = doc.add_paragraph(f"Report Version: v{report.version}  |  Generated: {created_str}")
    meta_para.runs[0].font.size = Pt(10)

    doc.add_heading("Executive Summary", level=1)
    doc.add_paragraph(report.executive_summary or "")

    sections = (
        report.structured_sections
        if isinstance(report.structured_sections, dict)
        else {}
    )
    for key, heading in _DOCX_SECTION_ORDER:
        body = str(sections.get(key) or "").strip()
        if not body:
            continue
        doc.add_heading(heading, level=1)
        for para in body.split("\n\n"):
            if para.strip():
                doc.add_paragraph(para.strip())

    citations = report.citations if isinstance(report.citations, list) else []
    if citations:
        doc.add_heading("References", level=1)
        for idx, item in enumerate(citations, start=1):
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "Untitled Source")
            url = str(item.get("url") or "")
            domain = str(item.get("domain") or "")
            pub_date = str(item.get("published_date") or "")[:10]
            score_100 = item.get("credibility_score_100")
            tier = str(item.get("credibility_tier") or "")
            if score_100 is None and item.get("credibility_score") is not None:
                score_100 = int(round(float(item["credibility_score"]) * 100))

            meta_parts = []
            if domain:
                meta_parts.append(domain)
            if pub_date:
                meta_parts.append(f"Published: {pub_date}")
            if score_100 is not None:
                meta_parts.append(f"Credibility: {score_100}/100" + (f" ({tier})" if tier else ""))

            line = f"[{idx}] {title}" + (f" ({' | '.join(meta_parts)})" if meta_parts else "")
            if url:
                line += f" — {url}"
            doc.add_paragraph(line)

    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()
