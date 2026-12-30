from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import re

from docx import Document as DocxDocument
from pypdf import PdfReader

SUPPORTED_EXTENSIONS = frozenset({".pdf", ".docx", ".txt"})
MAX_EXTRACTED_CHARS = 800_000

_HEADING_RE = re.compile(r"^(?:#{1,4}\s+.+|(?:chapter|section|part)\s+[\w\d.:-]+.*|[A-Z][A-Z0-9\s,&:/-]{4,60})$")


@dataclass(slots=True)
class ExtractedSegment:
    """Extracted document segment with optional page and section provenance."""

    text: str
    page: int | None = None
    section: str | None = None


def _validate_extension(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file extension '{ext or '(none)'}'. Allowed: .pdf, .docx, .txt."
        )
    return ext


def _detect_heading(text: str) -> str | None:
    for line in text.splitlines()[:4]:
        stripped = line.strip()
        if 3 <= len(stripped) <= 90 and _HEADING_RE.match(stripped):
            return stripped.lstrip("#").strip()
    return None


def _extract_pdf_segments(
    source: str | BytesIO,
    max_chars: int = MAX_EXTRACTED_CHARS,
) -> list[ExtractedSegment]:
    segments: list[ExtractedSegment] = []
    total = 0

    try:
        import fitz  # PyMuPDF

        doc = (
            fitz.open(stream=source.getvalue(), filetype="pdf")
            if isinstance(source, BytesIO)
            else fitz.open(source)
        )
        try:
            for idx, page in enumerate(doc, start=1):
                text = (page.get_text("text") or "").strip()
                if not text:
                    continue
                remaining = max_chars - total
                if remaining <= 0:
                    break
                bounded = text[:remaining]
                segments.append(
                    ExtractedSegment(
                        text=bounded,
                        page=idx,
                        section=_detect_heading(bounded),
                    )
                )
                total += len(bounded)
            if segments:
                return segments
        finally:
            doc.close()
    except ImportError:
        pass
    except Exception:
        pass

    reader = PdfReader(source)
    segments = []
    total = 0
    for idx, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if not text:
            continue
        remaining = max_chars - total
        if remaining <= 0:
            break
        bounded = text[:remaining]
        segments.append(
            ExtractedSegment(
                text=bounded,
                page=idx,
                section=_detect_heading(bounded),
            )
        )
        total += len(bounded)
    return segments


def _extract_docx_segments(
    source: str | BytesIO,
    max_chars: int = MAX_EXTRACTED_CHARS,
) -> list[ExtractedSegment]:
    doc = DocxDocument(source)
    segments: list[ExtractedSegment] = []
    current_section: str | None = None
    buffer: list[str] = []
    total = 0

    def _flush() -> None:
        if buffer:
            segments.append(
                ExtractedSegment(
                    text="\n\n".join(buffer),
                    page=None,
                    section=current_section,
                )
            )
            buffer.clear()

    for p in doc.paragraphs:
        text = p.text.strip() if p.text else ""
        if not text:
            continue
        style_name = getattr(getattr(p, "style", None), "name", "") or ""
        if style_name.lower().startswith("heading"):
            _flush()
            current_section = text[:120]
        remaining = max_chars - total
        if remaining <= 0:
            break
        bounded = text[:remaining]
        buffer.append(bounded)
        total += len(bounded) + 2

    _flush()
    return segments


def _extract_txt_segments_from_path(
    path: Path,
    max_chars: int = MAX_EXTRACTED_CHARS,
) -> list[ExtractedSegment]:
    """Stream-read plain text file in 64 KB blocks up to max_chars, tracking section headings."""
    chunks: list[str] = []
    remaining = max_chars
    encoding_used = "utf-8"
    try:
        with path.open("r", encoding="utf-8") as fh:
            while remaining > 0:
                block = fh.read(min(65536, remaining))
                if not block:
                    break
                chunks.append(block)
                remaining -= len(block)
    except UnicodeDecodeError:
        chunks = []
        remaining = max_chars
        encoding_used = "latin-1"
        with path.open("r", encoding=encoding_used, errors="replace") as fh:
            while remaining > 0:
                block = fh.read(min(65536, remaining))
                if not block:
                    break
                chunks.append(block)
                remaining -= len(block)

    return _split_text_by_sections("".join(chunks))


def _split_text_by_sections(text: str) -> list[ExtractedSegment]:
    segments: list[ExtractedSegment] = []
    current_section: str | None = None
    buffer: list[str] = []

    for line in text.splitlines():
        stripped = line.strip()
        if 3 <= len(stripped) <= 90 and _HEADING_RE.match(stripped):
            if buffer:
                body = "\n".join(buffer).strip()
                if body:
                    segments.append(ExtractedSegment(text=body, section=current_section))
                buffer.clear()
            current_section = stripped.lstrip("#").strip()
        buffer.append(line)

    if buffer:
        body = "\n".join(buffer).strip()
        if body:
            segments.append(ExtractedSegment(text=body, section=current_section))
    return segments


def _finalize_segments(segments: list[ExtractedSegment]) -> list[ExtractedSegment]:
    cleaned = [
        ExtractedSegment(
            text=seg.text.strip(),
            page=seg.page,
            section=seg.section,
        )
        for seg in segments
        if seg.text and seg.text.strip()
    ]
    if not cleaned:
        raise ValueError("No readable text could be extracted from the uploaded file.")
    return cleaned


def extract_segments_from_bytes(filename: str, content: bytes) -> list[ExtractedSegment]:
    """Extract page/section-annotated segments from uploaded .pdf, .docx, or .txt bytes."""
    ext = _validate_extension(filename)
    if not content:
        raise ValueError("Uploaded file is empty.")

    if ext == ".pdf":
        segments = _extract_pdf_segments(BytesIO(content))
    elif ext == ".docx":
        segments = _extract_docx_segments(BytesIO(content))
    else:
        bounded = content[: MAX_EXTRACTED_CHARS * 4]
        try:
            text = bounded.decode("utf-8")[:MAX_EXTRACTED_CHARS]
        except UnicodeDecodeError:
            text = bounded.decode("latin-1", errors="replace")[:MAX_EXTRACTED_CHARS]
        segments = _split_text_by_sections(text)

    return _finalize_segments(segments)


def extract_segments_from_path(filename: str, file_path: str) -> list[ExtractedSegment]:
    """Extract page/section-annotated segments from disk with bounded memory."""
    ext = _validate_extension(filename)
    path = Path(file_path)
    if not path.exists() or path.stat().st_size == 0:
        raise ValueError("Uploaded file is empty.")

    if ext == ".pdf":
        segments = _extract_pdf_segments(str(path))
    elif ext == ".docx":
        segments = _extract_docx_segments(str(path))
    else:
        segments = _extract_txt_segments_from_path(path)

    return _finalize_segments(segments)


def extract_text_from_bytes(filename: str, content: bytes) -> str:
    """Extract plain text from uploaded .pdf, .docx, or .txt bytes."""
    segments = extract_segments_from_bytes(filename, content)
    return "\n\n".join(seg.text for seg in segments)


def extract_text_from_path(filename: str, file_path: str) -> str:
    """Extract plain text from a .pdf, .docx, or .txt file stored on disk with bounded memory."""
    segments = extract_segments_from_path(filename, file_path)
    return "\n\n".join(seg.text for seg in segments)
