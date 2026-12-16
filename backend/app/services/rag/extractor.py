from io import BytesIO
from pathlib import Path

from docx import Document as DocxDocument
from pypdf import PdfReader

SUPPORTED_EXTENSIONS = frozenset({".pdf", ".docx", ".txt"})


def _validate_extension(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file extension '{ext or '(none)'}'. Allowed: .pdf, .docx, .txt."
        )
    return ext


def _extract_pdf_text(source: str | BytesIO) -> str:
    try:
        import fitz  # PyMuPDF

        if isinstance(source, BytesIO):
            doc = fitz.open(stream=source.getvalue(), filetype="pdf")
        else:
            doc = fitz.open(source)
        try:
            pages = [(page.get_text("text") or "").strip() for page in doc]
            extracted = "\n\n".join(p for p in pages if p)
            if extracted:
                return extracted
        finally:
            doc.close()
    except ImportError:
        pass
    except Exception:
        pass

    reader = PdfReader(source)
    pages = [(page.extract_text() or "").strip() for page in reader.pages]
    return "\n\n".join(p for p in pages if p)


def _extract_docx_text(source: str | BytesIO) -> str:
    doc = DocxDocument(source)
    paragraphs = [
        p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()
    ]
    return "\n\n".join(paragraphs)


def _finalize_extracted(extracted: str) -> str:
    cleaned = extracted.strip()
    if not cleaned:
        raise ValueError("No readable text could be extracted from the uploaded file.")
    return cleaned


def extract_text_from_bytes(filename: str, content: bytes) -> str:
    """Extract plain text from uploaded .pdf, .docx, or .txt bytes."""
    ext = _validate_extension(filename)
    if not content:
        raise ValueError("Uploaded file is empty.")

    if ext == ".pdf":
        extracted = _extract_pdf_text(BytesIO(content))
    elif ext == ".docx":
        extracted = _extract_docx_text(BytesIO(content))
    else:
        try:
            extracted = content.decode("utf-8")
        except UnicodeDecodeError:
            extracted = content.decode("latin-1", errors="replace")

    return _finalize_extracted(extracted)


def extract_text_from_path(filename: str, file_path: str) -> str:
    """Extract plain text from a .pdf, .docx, or .txt file stored on disk."""
    ext = _validate_extension(filename)
    path = Path(file_path)
    if not path.exists() or path.stat().st_size == 0:
        raise ValueError("Uploaded file is empty.")

    if ext == ".pdf":
        extracted = _extract_pdf_text(str(path))
    elif ext == ".docx":
        extracted = _extract_docx_text(str(path))
    else:
        try:
            extracted = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            extracted = path.read_text(encoding="latin-1", errors="replace")

    return _finalize_extracted(extracted)
