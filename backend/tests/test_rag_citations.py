"""V4.1.3 — RAG chunk 级引用与 Tool 摘要测试"""

from __future__ import annotations

import json

from app.agents.teller import run_mock_turn
from app.rag.citations import (
    doc_to_citation,
    documents_to_citations,
    extract_rag_meta,
    make_snippet,
    parse_kb_tool_payload,
    summarize_rag_tool_result,
)
from app.tools.kbase import search_teller_knowledge


def test_doc_to_citation_includes_chunk_fields():
    doc = {
        "id": "kb_001#0",
        "doc_id": "kb_001",
        "chunk_id": "kb_001#0",
        "title": "大额取款预约",
        "category": "现金业务",
        "content": "单笔取现超过 5 万元需提前预约。",
        "score": 0.92,
        "retrieval_method": "hybrid",
    }
    cite = doc_to_citation(doc)
    assert cite["chunk_id"] == "kb_001#0"
    assert cite["doc_id"] == "kb_001"
    assert cite["score"] == 0.92
    assert cite["retrieval_method"] == "hybrid"
    assert "5 万" in cite["snippet"]


def test_make_snippet_truncates_long_text():
    long_text = "A" * 200
    snippet = make_snippet(long_text, max_len=50)
    assert len(snippet) <= 50
    assert snippet.endswith("…")


def test_summarize_rag_tool_result_shows_chunk_and_method():
    payload = {
        "rag_backend": "hybrid",
        "retrieval_method": "hybrid",
        "count": 1,
        "documents": [
            {
                "id": "kb_001#0",
                "doc_id": "kb_001",
                "chunk_id": "kb_001#0",
                "title": "大额取款预约",
                "category": "现金业务",
                "content": "单笔取现超过 5 万元需提前预约。",
                "score": 0.88,
                "retrieval_method": "hybrid",
            }
        ],
    }
    summary = summarize_rag_tool_result(json.dumps(payload, ensure_ascii=False))
    assert "kb_001#0" in summary
    assert "hybrid" in summary
    assert "backend=hybrid" in summary


def test_extract_rag_meta_top_ids():
    payload = search_teller_knowledge("大额取款需要预约吗？", top_k=2)
    meta = extract_rag_meta(payload)
    assert meta["count"] >= 1
    assert meta["top_chunk_ids"]
    assert meta["retrieval_method"]


def test_parse_kb_tool_payload():
    payload = search_teller_knowledge("信用卡挂失流程", top_k=1)
    raw = json.dumps(payload, ensure_ascii=False)
    citations, rag_meta = parse_kb_tool_payload(raw)
    assert len(citations) >= 1
    assert citations[0]["chunk_id"]
    assert rag_meta is not None
    assert rag_meta["top_chunk_ids"]


def test_documents_to_citations_dedupes_by_chunk_id():
    docs = [
        {"id": "a#0", "chunk_id": "a#0", "doc_id": "a", "title": "A", "content": "x"},
        {"id": "a#0", "chunk_id": "a#0", "doc_id": "a", "title": "A dup", "content": "y"},
    ]
    cites = documents_to_citations(docs)
    assert len(cites) == 1


def test_teller_mock_turn_exposes_rich_citations(monkeypatch):
    monkeypatch.setenv("MOCK_AGENT", "true")
    import app.agents.teller as teller_mod
    import app.config as config_mod
    from tests.conftest import make_test_settings

    s = make_test_settings()
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    monkeypatch.setattr(teller_mod, "settings", s, raising=False)

    _reply, tool_calls, citations = run_mock_turn("大额取款需要预约吗？", "cite-test")
    assert tool_calls[0].rag_meta is not None
    assert tool_calls[0].rag_meta.get("top_chunk_ids")
    assert "kb_001#0" in tool_calls[0].result_summary
    assert citations[0]["chunk_id"]


def test_health_version_413(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["version"] == "5.7.0"
