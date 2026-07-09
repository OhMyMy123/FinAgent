"""V4.1.4 �?RAG Eval 2.0 paraphrase 测试"""

from __future__ import annotations

import pytest

from app.session_store import clear_session
from eval.rag_eval import (
    evaluate_agent_paraphrase,
    evaluate_retrieval_paraphrase,
    load_rag_paraphrase_groups,
    recall_hit,
    run_rag_eval_suite,
    summarize_rag_metrics,
)
from eval.runner import run_full_eval_suite, summarize_results


@pytest.fixture(scope="module")
def paraphrase_groups():
    return load_rag_paraphrase_groups()


def test_load_rag_paraphrase_groups(paraphrase_groups):
    assert len(paraphrase_groups) >= 4
    group = paraphrase_groups[0]
    assert group["expected_chunk_id"]
    assert len(group["messages"]) >= 2
    assert group.get("agent")


def test_recall_hit_helper():
    docs = [{"chunk_id": "kb_001#0"}, {"chunk_id": "kb_002#0"}]
    assert recall_hit(docs, "kb_001#0", 1)
    assert recall_hit(docs, "kb_002#0", 2)
    assert not recall_hit(docs, "kb_003#0", 2)


def test_retrieval_paraphrase_cash_withdrawal(mock_mode, paraphrase_groups):
    group = next(g for g in paraphrase_groups if g["id"] == "cash_withdrawal")
    results = evaluate_retrieval_paraphrase(group)
    assert len(results) == len(group["messages"])
    assert all(r.passed for r in results), [(r.case_id, r.errors) for r in results if not r.passed]


def test_agent_paraphrase_cash_withdrawal(mock_mode, paraphrase_groups):
    group = next(g for g in paraphrase_groups if g["id"] == "cash_withdrawal")
    results = evaluate_agent_paraphrase(group)
    assert len(results) == len(group["messages"])
    assert all(r.passed for r in results), [(r.case_id, r.errors) for r in results if not r.passed]
    for i in range(len(group["messages"])):
        clear_session(f"eval-rag-cash_withdrawal-{i}")


@pytest.mark.eval
def test_rag_eval_suite_all_pass(mock_mode):
    results = run_rag_eval_suite()
    summary = summarize_rag_metrics(results)
    assert summary["retrieval_pass_rate"] == 100.0
    assert summary["agent_pass_rate"] == 100.0
    for r in results:
        if "_agent_" in r.case_id:
            group_id, idx = r.case_id.split("_agent_")
            clear_session(f"eval-rag-{group_id}-{idx}")


def test_rag_eval_suite_all_pass_cleanup(mock_mode):
    results = run_rag_eval_suite()
    assert all(r.passed for r in results), [(r.case_id, r.errors) for r in results if not r.passed]
    for r in results:
        if "_agent_" in r.case_id:
            group_id, idx = r.case_id.split("_agent_")
            clear_session(f"eval-rag-{group_id}-{idx}")


def test_full_eval_suite_includes_rag(mock_mode):
    results = run_full_eval_suite(include_rag=True)
    summary = summarize_results(results)
    assert summary["total"] >= 20
    assert "rag_metrics" in summary
    assert summary["rag_metrics"]["retrieval_total"] >= 12


def test_health_version_415(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["version"] == "4.5.0"
