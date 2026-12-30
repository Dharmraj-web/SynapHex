import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
import uuid

import pytest

from app.core.config import settings
from app.services.llm.base import LLMResponse
from app.services.rag import pipeline as rag_pipeline
from app.services.rag.chunker import chunk_segments, chunk_text
from app.services.rag.extractor import (
    ExtractedSegment,
    extract_segments_from_bytes,
    extract_text_from_bytes,
    extract_text_from_path,
)


def test_extract_text_from_bytes_txt_and_unsupported_ext() -> None:
    text = extract_text_from_bytes("notes.txt", b"Synaphex pgvector RAG pipeline")
    assert text == "Synaphex pgvector RAG pipeline"

    with pytest.raises(ValueError, match="Unsupported file extension"):
        extract_text_from_bytes("archive.zip", b"12345")


def test_max_upload_size_is_1_gb_and_extract_text_from_path(tmp_path: Path) -> None:
    assert settings.MAX_UPLOAD_SIZE_BYTES == 1024 * 1024 * 1024

    sample_file = tmp_path / "large_notes.txt"
    sample_file.write_text("Streamed ingestion from temporary disk path.", encoding="utf-8")

    extracted = extract_text_from_path("large_notes.txt", str(sample_file))
    assert extracted == "Streamed ingestion from temporary disk path."


def test_chunk_text_and_segments_preserve_boundaries_and_metadata() -> None:
    words = [f"token{i}" for i in range(180)]
    long_text = " ".join(words)

    chunks = chunk_text(long_text, chunk_size=200, overlap=40)
    assert len(chunks) > 1
    assert all(len(c) <= 200 for c in chunks)
    first_tail_word = chunks[0].split()[-1]
    assert first_tail_word in chunks[1]

    segments = extract_segments_from_bytes(
        "report.txt",
        b"# Executive Summary\nBattery pack prices fell below $80/kWh in 2025.\n\n# Outlook\nMass adoption accelerates.",
    )
    pieces = chunk_segments(segments, chunk_size=900, overlap=150)
    assert len(pieces) >= 2
    assert pieces[0].section == "Executive Summary"
    assert pieces[1].section == "Outlook"


def test_parallel_batch_embeddings_preserve_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_provider = MagicMock()

    async def fake_embed_texts(texts: list[str]) -> list[list[float]]:
        return [[float(len(t))] * 768 for t in texts]

    fake_provider.embed_texts = AsyncMock(side_effect=fake_embed_texts)
    monkeypatch.setattr(rag_pipeline, "get_llm_provider", lambda: fake_provider)

    pieces = [
        rag_pipeline.ChunkPiece(content=f"chunk-{i}", page=1, section="Intro")
        for i in range(40)
    ]
    vectors = asyncio.run(
        rag_pipeline._embed_chunks_parallel_batches(pieces, "doc-test-id")
    )
    assert len(vectors) == 40
    assert vectors[0][0] == len("chunk-0")
    assert vectors[39][0] == len("chunk-39")
    assert fake_provider.embed_texts.await_count == 2  # 32 + 8


def test_answer_document_question_returns_grounded_answer_and_references(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    chunk_0 = SimpleNamespace(
        id=uuid.uuid4(),
        chunk_index=0,
        content="Synaphex uses pgvector HNSW indexes with 768-dimensional Gemini embeddings.",
        metadata_={"page": 2, "section": "Vector Architecture"},
    )
    chunk_1 = SimpleNamespace(
        id=uuid.uuid4(),
        chunk_index=1,
        content="All uploaded documents are isolated per authenticated user_id.",
        metadata_={"page": 3, "section": "Security"},
    )

    mock_scalars = MagicMock()
    mock_scalars.all.return_value = [chunk_0, chunk_1]
    mock_db = MagicMock()
    mock_db.scalars.return_value = mock_scalars

    fake_provider = MagicMock()
    fake_provider.embed_text = AsyncMock(return_value=[0.01] * 768)
    fake_provider.generate_text = AsyncMock(
        return_value=LLMResponse(
            text="Synaphex uses 768-dimensional embeddings indexed with pgvector HNSW [Page 2].",
            provider="google",
            model_name="gemini-3.8-flash",
            input_tokens=64,
            output_tokens=22,
            latency_ms=110,
        )
    )

    monkeypatch.setattr(rag_pipeline, "get_llm_provider", lambda: fake_provider)
    mock_record_usage = MagicMock()
    monkeypatch.setattr(rag_pipeline, "record_usage", mock_record_usage)

    result = asyncio.run(
        rag_pipeline.answer_document_question(
            db=mock_db,
            user_id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            question="How does Synaphex index embeddings?",
        )
    )

    assert "768-dimensional" in result["answer"]
    assert len(result["references"]) == 2
    assert result["references"][0]["chunk_index"] == 0
    assert result["references"][0]["page"] == 2
    assert result["references"][0]["section"] == "Vector Architecture"
    assert "pgvector HNSW" in result["references"][0]["snippet"]
    assert result["source_references"] == result["references"]
    mock_record_usage.assert_called_once()


def test_answer_document_question_empty_chunks_refuses_hallucination(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mock_scalars = MagicMock()
    mock_scalars.all.return_value = []
    mock_db = MagicMock()
    mock_db.scalars.return_value = mock_scalars

    fake_provider = MagicMock()
    fake_provider.embed_text = AsyncMock(return_value=[0.01] * 768)
    monkeypatch.setattr(rag_pipeline, "get_llm_provider", lambda: fake_provider)

    result = asyncio.run(
        rag_pipeline.answer_document_question(
            db=mock_db,
            user_id=uuid.uuid4(),
            document_id=uuid.uuid4(),
            question="What is the stock price of Apple today?",
        )
    )

    assert (
        result["answer"]
        == "Based on the uploaded document, there is no information available to answer this question."
    )
    assert result["references"] == []
