# -*- coding: utf-8 -*-
"""V5.6 semantic cache / context / agentic RAG unit tests."""

from __future__ import annotations

import app.config as config_mod
from app.cache.semantic_cache import (
    cache_stats,
    clear_semantic_cache,
    lookup_semantic_cache,
    store_semantic_cache,
)
from app.context.engineering import prepare_llm_messages, truncate_text
from app.rag.agentic import heuristic_rewrite_query, search_with_agentic
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage


def _enable_v56_flags(**kwargs) -> None:
    s = config_mod.settings
    s.semantic_cache_enabled = True
    s.semantic_cache_similarity = 0.99
    s.context_engineering_enabled = True
    s.context_max_turns = 2
    s.context_max_tool_chars = 40
    s.agentic_rag_enabled = True
    s.agentic_rag_min_score = 100.0
    s.agentic_rag_max_rewrites = 1
    for k, v in kwargs.items():
        setattr(s, k, v)


def _isolate_cache(monkeypatch) -> None:
    """单测只用内存桶，禁止写入真实 Redis（曾污染 customer 会话为 bill ok）。"""
    monkeypatch.setattr("app.checkpoint._get_redis", lambda: None)
    clear_semantic_cache()


def test_truncate_text():
    assert truncate_text("abcdefghij", 20) == "abcdefghij"
    out = truncate_text("abcdefghij" * 10, 30)
    assert "[truncated]" in out
    assert len(out) <= 30


def test_prepare_llm_messages_trims_turns_and_tools():
    _enable_v56_flags()
    msgs = []
    for i in range(5):
        msgs.append(HumanMessage(content=f"u{i}"))
        msgs.append(AIMessage(content=f"a{i}"))
        msgs.append(ToolMessage(content="X" * 200, tool_call_id=f"t{i}"))
    prepared = prepare_llm_messages(msgs, max_turns=2, max_tool_chars=40)
    humans = [m for m in prepared if isinstance(m, HumanMessage)]
    assert len(humans) == 2
    tools = [m for m in prepared if isinstance(m, ToolMessage)]
    assert tools
    assert all(len(str(t.content)) <= 40 for t in tools)


def test_semantic_cache_hit_and_user_isolation(monkeypatch):
    _isolate_cache(monkeypatch)
    _enable_v56_flags(semantic_cache_similarity=0.5)

    bill = "\u8d26\u5355"  # 账单

    def fake_embed(text: str):
        return [1.0, 0.0, 0.0] if bill in text else [0.0, 1.0, 0.0]

    monkeypatch.setattr("app.cache.semantic_cache._embed", fake_embed)

    assert store_semantic_cache(
        "\u8fd9\u6708\u8d26\u5355\u591a\u5c11",
        user_id="u1",
        scene="credit_card",
        reply="total 8520",
        mode="mock",
    )
    hit = lookup_semantic_cache(
        "\u8d26\u5355\u591a\u5c11\u94b1", user_id="u1", scene="credit_card"
    )
    assert hit is not None
    assert hit["cache_hit"] is True
    assert "8520" in hit["reply"]

    miss_other_user = lookup_semantic_cache(
        "\u8d26\u5355\u591a\u5c11\u94b1", user_id="u2", scene="credit_card"
    )
    assert miss_other_user is None

    stats = cache_stats()
    assert stats["hits"] >= 1
    assert stats["stores"] >= 1


def test_heuristic_rewrite_expands_aml():
    out = heuristic_rewrite_query(
        "\u53cd\u6d17\u94b1\u76f8\u5173\u89c4\u5b9a\u662f\u4ec0\u4e48 \u7b80\u8981\u8bf4\u4e0b"
    )
    assert "AML" in out or "\u5ba2\u6237\u8eab\u4efd" in out


def test_agentic_rag_sets_rewrite_fields(monkeypatch):
    _enable_v56_flags(agentic_rag_min_score=999.0)
    calls = {"n": 0}

    def fake_search(query: str, top_k: int = 3):
        calls["n"] += 1
        score = 0.1 if calls["n"] == 1 else 5.0
        return {
            "query": query,
            "count": 1,
            "documents": [
                {
                    "id": "c1",
                    "doc_id": "d1",
                    "chunk_id": "c1",
                    "title": "t",
                    "category": "reg",
                    "content": "body",
                    "score": score,
                    "chunk_index": 0,
                    "retrieval_method": "keyword",
                }
            ],
            "retrieval_method": "keyword",
            "rag_backend": "keyword",
            "rerank_applied": False,
        }

    monkeypatch.setattr("app.rag.agentic.search_knowledge", fake_search)
    monkeypatch.setattr("app.rag.agentic.rewrite_query", lambda q: q + " AML")
    result = search_with_agentic("\u53cd\u6d17\u94b1\u89c4\u5b9a", top_k=3)
    assert result["agentic_rewritten"] is True
    assert result["rewrite_count"] == 1
    assert result["rewritten_query"]
    assert calls["n"] == 2


def test_normalize_bill_paraphrases_match():
    from app.cache.semantic_cache import normalize_cache_query

    a = normalize_cache_query("查2026-05账单")
    b = normalize_cache_query("帮我看看本月账单")
    c = normalize_cache_query("查一下26年5月份账单")
    assert a == b
    assert a == c
    assert "2026-05" in a
    assert "账单" in a


def test_bill_paraphrase_cache_hit_via_normalize(monkeypatch):
    _isolate_cache(monkeypatch)
    _enable_v56_flags(semantic_cache_similarity=0.99)

    monkeypatch.setattr(
        "app.cache.semantic_cache._embed",
        lambda text: [1.0, 0.0, 0.0],
    )
    # 禁止使用真实 customer_001，避免污染线上 Redis
    assert store_semantic_cache(
        "查2026-05账单",
        user_id="eval_cache_user",
        scene="credit_card",
        reply="bill summary for tests only",
        mode="mock",
        workflow_id="anomaly_detection",
        workflow_name="异常消费分析",
    )
    hit = lookup_semantic_cache(
        "帮我看看本月账单",
        user_id="eval_cache_user",
        scene="credit_card",
    )
    assert hit is not None
    assert hit["cache_hit"] is True
    assert hit["cache_score"] == 1.0
    assert "bill summary for tests only" in hit["reply"]
    clear_semantic_cache()


def test_should_cache_allows_bill_workflows():
    from app.cache.semantic_cache import should_cache_result

    assert should_cache_result(
        {
            "guard_passed": True,
            "reply": "ok",
            "workflow_id": "anomaly_detection",
        }
    )
    assert should_cache_result(
        {
            "guard_passed": True,
            "reply": "ok",
            "workflow_id": "installment_plan",
        }
    )
    assert not should_cache_result(
        {
            "guard_passed": True,
            "reply": "ok",
            "workflow_id": "due_date_change",
        }
    )
    assert not should_cache_result(
        {
            "guard_passed": True,
            "reply": "ok",
            "awaiting_confirmation": True,
            "workflow_id": "anomaly_detection",
        }
    )


def test_health_version_v56():
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    data = client.get("/api/health").json()
    assert data["version"] == "5.7.0"
    assert "semantic_cache_enabled" in data
    assert "agentic_rag_enabled" in data
    assert "context_engineering_enabled" in data