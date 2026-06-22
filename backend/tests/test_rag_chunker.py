"""V4.1.0 — 柜员知识库 chunk 切块测试"""

from app.rag.chunker import (
    build_chunks_from_document,
    build_chunks_from_documents,
    load_chunks,
    load_source_documents,
)


def test_load_source_documents_count():
    docs = load_source_documents()
    assert len(docs) == 6
    assert docs[0]["id"] == "kb_001"


def test_build_chunks_unique_ids():
    docs = load_source_documents()
    chunks = build_chunks_from_documents(docs)
    assert len(chunks) >= 6
    ids = {c.chunk_id for c in chunks}
    assert len(ids) == len(chunks)
    assert all("#" in cid for cid in ids)


def test_short_document_single_chunk():
    doc = load_source_documents()[0]
    chunks = build_chunks_from_document(doc)
    assert len(chunks) == 1
    assert chunks[0].chunk_id == "kb_001#0"
    assert chunks[0].doc_id == "kb_001"
    assert "5 万元" in chunks[0].content


def test_long_document_splits_into_multiple_chunks():
    doc = {
        "id": "kb_long",
        "title": "长制度",
        "category": "测试",
        "keywords": ["测试"],
        "content": "第一句。" * 80,
    }
    chunks = build_chunks_from_document(doc, max_chars=120, overlap=10)
    assert len(chunks) > 1
    assert chunks[0].chunk_index == 0
    assert chunks[1].chunk_index == 1


def test_load_chunks_from_file():
    chunks = load_chunks()
    assert len(chunks) == 6
    assert chunks[0].chunk_id == "kb_001#0"
