from dataclasses import dataclass
import re
from typing import Iterable

from app.services.rag.extractor import ExtractedSegment


@dataclass(slots=True)
class ChunkPiece:
    """Chunked document text retaining page and section provenance."""

    content: str
    page: int | None = None
    section: str | None = None


def _find_semantic_boundary(text: str, start: int, end: int, min_pos: int) -> int:
    """Prefer paragraph, line, sentence, then word boundaries so thoughts/tables stay intact."""
    for sep in ("\n\n", "\n", ". ", "? ", "! "):
        pos = text.rfind(sep, min_pos, end)
        if pos > start:
            return pos + (1 if sep in {". ", "? ", "! "} else 0)
    space_pos = text.rfind(" ", min_pos, end)
    if space_pos > start:
        return space_pos
    return end


def chunk_text(
    text: str,
    chunk_size: int = 900,
    overlap: int = 150,
) -> list[str]:
    """Split text into overlapping chunks respecting paragraph, sentence, and word boundaries."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive.")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be >= 0 and less than chunk_size.")

    # Preserve paragraph breaks while collapsing redundant spaces on individual lines
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    normalized = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    if not normalized:
        return []

    if len(normalized) <= chunk_size:
        return [normalized]

    chunks: list[str] = []
    start = 0
    step = chunk_size - overlap

    while start < len(normalized):
        end = min(start + chunk_size, len(normalized))
        if end < len(normalized):
            min_pos = start + max(1, chunk_size // 2)
            end = _find_semantic_boundary(normalized, start, end, min_pos)

        chunk = normalized[start:end].strip()
        if chunk:
            chunks.append(chunk)

        if end >= len(normalized):
            break

        next_start = end - overlap
        if next_start > start:
            # Align overlap start to a clean word boundary when possible
            space_align = normalized.find(" ", next_start, end)
            start = space_align + 1 if space_align != -1 else next_start
        else:
            start = start + step

    return chunks


def chunk_segments(
    segments: Iterable[ExtractedSegment],
    chunk_size: int = 900,
    overlap: int = 150,
) -> list[ChunkPiece]:
    """Chunk extracted segments while preserving page numbers and section headings."""
    pieces: list[ChunkPiece] = []
    for seg in segments:
        for part in chunk_text(seg.text, chunk_size=chunk_size, overlap=overlap):
            pieces.append(
                ChunkPiece(
                    content=part,
                    page=seg.page,
                    section=seg.section,
                )
            )
    return pieces
