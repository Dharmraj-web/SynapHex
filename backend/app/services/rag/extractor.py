from io import BytesIO
from pathlib import Path

from docx import Document as DocxDocument
from pypdf import PdfReader

SUPPORTED_EXTENSIONS = frozenset({".pdf", ".docx", ".txt"})


def extract_text_from_bytes(filename: str, content: bytes) -> str:
    """Extract plain text from uploaded .pdf, .docx, or .txt bytes."""
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file extension '{ext or '(none)'}'. Allowed: .pdf, .docx, .txt."
        )

    if not content:
        raise ValueError("Uploaded file is empty.")

    if ext == ".pdf":
        reader = PdfReader(BytesIO(content))
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
        extracted = "\n\n".join(p for p in pages if p)
    elif ext == ".docx":
        doc = DocxDocument(BytesIO(content))
        paragraphs = [p.text.strip() for p in doc.paragraphs if p.text and p.text.strip()]
        extracted = "\n\n".join(paragraphs)
    else:
        try:
            extracted = content.decode("utf-8")
        except UnicodeDecodeError:
            extracted = content.decode("latin-1", errors="replace")

    cleaned = extracted.strip()
    if not cleaned:
        raise ValueError("No readable text could be extracted from the uploaded file.")
    return cleaned
