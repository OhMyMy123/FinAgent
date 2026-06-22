"""V4.1.0 — 柜员 RAG chunk 级关键词检索测试"""

from app.rag.chunker import load_chunks
from app.rag.keyword_retriever import search_chunks_keyword
from app.tools.kbase import search_teller_knowledge


def test_keyword_search_hits_large_withdrawal():
    chunks = list(load_chunks())
    hits = search_chunks_keyword("大额取款需要预约吗？", chunks, top_k=2)
    assert hits
    assert hits[0].doc_id == "kb_001"
    assert hits[0].chunk_id == "kb_001#0"
    assert hits[0].retrieval_method == "keyword"
    assert hits[0].score > 0


def test_search_knowledge_api_shape():
    result = search_teller_knowledge("信用卡挂失流程", top_k=2)
    assert result["count"] >= 1
    assert result["rag_backend"] == "keyword"
    assert result["retrieval_method"] == "keyword"
    doc = result["documents"][0]
    assert doc["chunk_id"]
    assert doc["doc_id"]
    assert doc["id"] == doc["chunk_id"]
    assert "retrieval_method" in doc


def test_v410_health_rag_fields(client, mock_mode):
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["version"] == "4.1.1"
    assert data["rag_backend"] == "keyword"
    assert data["rag_chunk_count"] >= 6
