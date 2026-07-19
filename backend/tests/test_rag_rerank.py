"""V4.1.5 — 柜员 RAG Rerank 测试"""

from __future__ import annotations

from app.rag.models import SearchDocument
from app.rag.reranker import (
    HeuristicReranker,
    apply_rerank,
    heuristic_relevance_score,
    recall_candidate_k,
)
from app.rag.retriever import search_knowledge
from app.tools.kbase import search_teller_knowledge


def _doc(chunk_id: str, title: str, content: str, score: float, method: str = "hybrid") -> SearchDocument:
    doc_id = chunk_id.split("#")[0]
    return SearchDocument(
        id=chunk_id,
        doc_id=doc_id,
        chunk_id=chunk_id,
        title=title,
        category="test",
        content=content,
        score=score,
        retrieval_method=method,
    )


def test_heuristic_rerank_promotes_relevant_chunk():
    query = "取现超过五万需要预约吗"
    candidates = [
        _doc("kb_006#0", "借记卡密码重置", "密码重置须本人持有效身份证件", 0.9),
        _doc("kb_001#0", "大额取款预约", "单笔取现超过 5 万元需提前预约", 0.5),
    ]
    reranker = HeuristicReranker()
    ranked = reranker.rerank(query, candidates, top_k=2)
    assert ranked[0].chunk_id == "kb_001#0"
    assert ranked[0].recall_score == 0.5
    assert ranked[0].score > ranked[1].score
    assert ranked[0].retrieval_method == "hybrid_rerank"


def test_heuristic_score_prefers_cash_withdrawal_content():
    cash = _doc("kb_001#0", "大额取款预约", "单笔取现超过 5 万元需提前预约", 0.2)
    other = _doc("kb_006#0", "借记卡密码重置", "密码重置须本人持有效身份证件", 0.9)
    q = "柜台提现五万以上怎么办"
    assert heuristic_relevance_score(q, cash) > heuristic_relevance_score(q, other)


def test_apply_rerank_disabled(monkeypatch):
    monkeypatch.setenv("RAG_RERANK_ENABLED", "false")
    import app.config as config_mod
    from tests.conftest import make_test_settings

    s = make_test_settings()
    monkeypatch.setattr(config_mod, "settings", s, raising=False)

    docs = [_doc("kb_002#0", "B", "b", 1.0), _doc("kb_001#0", "A", "a", 2.0)]
    out, method, applied = apply_rerank("test", docs, top_k=1, base_method="keyword")
    assert applied is False
    assert out[0].chunk_id == "kb_002#0"
    assert method == "keyword"


def test_recall_candidate_k_expands_when_rerank_on(monkeypatch):
    monkeypatch.setenv("RAG_RERANK_ENABLED", "true")
    monkeypatch.setenv("RAG_RERANK_CANDIDATE_K", "6")
    import app.config as config_mod
    from tests.conftest import make_test_settings

    s = make_test_settings()
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    assert recall_candidate_k(3) >= 6


def test_search_knowledge_applies_rerank(monkeypatch):
    monkeypatch.setenv("RAG_RERANK_ENABLED", "true")
    monkeypatch.setenv("RAG_BACKEND", "keyword")
    import app.config as config_mod
    from app.rag.retriever import clear_rag_cache
    from tests.conftest import make_test_settings

    s = make_test_settings()
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    clear_rag_cache()

    result = search_knowledge("取现超过五万需要预约吗", top_k=2)
    assert result["rerank_applied"] is True
    assert "rerank" in result["retrieval_method"]
    assert result["documents"][0]["chunk_id"] == "kb_001#0"


def test_kbase_tool_payload_includes_rerank(monkeypatch):
    monkeypatch.setenv("RAG_RERANK_ENABLED", "true")
    monkeypatch.setenv("RAG_BACKEND", "keyword")
    import app.config as config_mod
    from app.rag.retriever import clear_rag_cache
    from tests.conftest import make_test_settings

    s = make_test_settings()
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    clear_rag_cache()

    result = search_teller_knowledge("大额取款需要预约吗？", top_k=2)
    assert result["documents"][0]["chunk_id"] == "kb_001#0"
    assert result.get("rerank_applied") is True


def test_health_version_415(client, monkeypatch):
    import app.config as config_mod
    from tests.conftest import make_test_settings

    s = make_test_settings()
    s.rag_rerank_enabled = True
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["version"] == "5.7.0"
    assert data.get("rag_rerank_enabled") is True
