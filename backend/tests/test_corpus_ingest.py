"""V5.0 corpus ingest smoke tests."""

from __future__ import annotations

from app.rag.chunker import build_chunks_from_documents
from app.rag.corpus_ingest import DEFAULT_MANIFEST_PATH


def test_manifest_optional():
    if not DEFAULT_MANIFEST_PATH.is_file():
        return
    text = DEFAULT_MANIFEST_PATH.read_text(encoding="utf-8")
    assert "summary" in text or "documents" in text


def test_build_chunks_from_documents_basic():
    docs = [
        {
            "id": "d1",
            "title": "t",
            "category": "guide",
            "content": ("hello world " * 40),
        }
    ]
    chunks = build_chunks_from_documents(docs)
    assert len(chunks) >= 1
