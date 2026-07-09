"""V4.1.4 — 柜员 RAG Eval 2.0（paraphrase recall + Agent E2E）"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from eval.runner import EvalResult, _validate_expectations, configure_mock_mode

DEFAULT_RAG_CASES_PATH = Path(__file__).resolve().parent / "rag_paraphrase_cases.yaml"


def load_rag_paraphrase_groups(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    cases_path = path or DEFAULT_RAG_CASES_PATH
    with cases_path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    groups = data.get("groups") or []
    if not groups:
        raise ValueError(f"未找到 RAG paraphrase 用例组: {cases_path}")
    return groups


def chunk_ids_in_top_k(documents: List[Dict[str, Any]], k: int) -> List[str]:
    return [str(d.get("chunk_id") or d.get("id", "")) for d in documents[:k]]


def recall_hit(documents: List[Dict[str, Any]], expected_chunk_id: str, k: int) -> bool:
    return expected_chunk_id in chunk_ids_in_top_k(documents, k)


def precision_at_1(documents: List[Dict[str, Any]], expected_chunk_id: str) -> bool:
    top1 = chunk_ids_in_top_k(documents, 1)
    return bool(top1) and top1[0] == expected_chunk_id


def mrr_at_k(documents: List[Dict[str, Any]], expected_chunk_id: str, k: int) -> float:
    for rank, cid in enumerate(chunk_ids_in_top_k(documents, k), start=1):
        if cid == expected_chunk_id:
            return round(1.0 / rank, 4)
    return 0.0


def evaluate_retrieval_paraphrase(
    group: Dict[str, Any],
    *,
    search_fn=None,
) -> List[EvalResult]:
    if search_fn is None:
        from app.tools.kbase import search_teller_knowledge

        search_fn = search_teller_knowledge

    group_id = group["id"]
    expected = group["expected_chunk_id"]
    top_k = int(group.get("top_k") or 3)
    category = group.get("category", "rag_retrieval")
    results: List[EvalResult] = []

    for idx, message in enumerate(group.get("messages") or []):
        started = time.perf_counter()
        errors: List[str] = []
        actual: Dict[str, Any] = {}
        case_id = f"{group_id}_retrieval_{idx}"

        try:
            payload = search_fn(message, top_k=top_k)
            documents = payload.get("documents") or []
            hit_ids = chunk_ids_in_top_k(documents, top_k)
            hit = recall_hit(documents, expected, top_k)
            p_at_1 = precision_at_1(documents, expected)
            mrr = mrr_at_k(documents, expected, top_k)
            actual = {
                "message": message,
                "expected_chunk_id": expected,
                "top_k": top_k,
                "hit": hit,
                "precision_at_1": p_at_1,
                "mrr_at_k": mrr,
                "chunk_ids": hit_ids,
                "retrieval_method": payload.get("retrieval_method"),
                "rag_backend": payload.get("rag_backend"),
                "rerank_applied": payload.get("rerank_applied"),
            }
            if not hit:
                errors.append(
                    f"Recall@{top_k} 未命中 {expected!r}，实际 Top-{top_k}: {hit_ids}"
                )
            if group.get("expect_top1", False) and not p_at_1:
                top1 = hit_ids[0] if hit_ids else None
                errors.append(
                    f"Precision@1 期望 Top1={expected!r}，实际 Top1={top1!r}，Top-{top_k}={hit_ids}"
                )
        except Exception as exc:  # noqa: BLE001
            errors = [f"检索异常: {exc}"]

        duration_ms = (time.perf_counter() - started) * 1000
        results.append(
            EvalResult(
                case_id=case_id,
                category=category,
                path="retrieval",
                passed=len(errors) == 0,
                duration_ms=round(duration_ms, 2),
                errors=errors,
                actual=actual,
            )
        )
    return results


def evaluate_agent_paraphrase(
    group: Dict[str, Any],
    *,
    run_agent=None,
) -> List[EvalResult]:
    if run_agent is None:
        from app.agent import run_agent as _run_agent

        run_agent = _run_agent

    group_id = group["id"]
    agent_cfg = group.get("agent") or {}
    expect = {k: v for k, v in agent_cfg.items() if k not in ("scene",)}
    scene = agent_cfg.get("scene", "teller")
    category = group.get("category", "rag_paraphrase")
    results: List[EvalResult] = []

    for idx, message in enumerate(group.get("messages") or []):
        started = time.perf_counter()
        errors: List[str] = []
        actual: Dict[str, Any] = {}
        case_id = f"{group_id}_agent_{idx}"
        sid = f"eval-rag-{group_id}-{idx}"

        try:
            result = run_agent(message, session_id=sid, scene=scene)
            actual = {
                "message": message,
                "scene": result.get("scene"),
                "guard_passed": result.get("guard_passed"),
                "tools": [
                    tc.name if hasattr(tc, "name") else tc.get("name")
                    for tc in (result.get("tool_calls") or [])
                ],
                "citations": [
                    c.get("chunk_id") if isinstance(c, dict) else getattr(c, "chunk_id", None)
                    for c in (result.get("citations") or [])
                ],
            }
            errors = _validate_expectations(expect, result)
        except Exception as exc:  # noqa: BLE001
            errors = [f"Agent 执行异常: {exc}"]

        duration_ms = (time.perf_counter() - started) * 1000
        results.append(
            EvalResult(
                case_id=case_id,
                category=category,
                path="sync",
                passed=len(errors) == 0,
                duration_ms=round(duration_ms, 2),
                errors=errors,
                actual=actual,
            )
        )
    return results


def run_rag_eval_suite(
    path: Optional[Path] = None,
    *,
    mock: bool = True,
    include_retrieval: bool = True,
    include_agent: bool = True,
) -> List[EvalResult]:
    if mock:
        configure_mock_mode()
    groups = load_rag_paraphrase_groups(path)
    results: List[EvalResult] = []
    for group in groups:
        if include_retrieval:
            results.extend(evaluate_retrieval_paraphrase(group))
        if include_agent:
            results.extend(evaluate_agent_paraphrase(group))
    return results


def _group_id_from_case(case_id: str) -> str:
    for suffix in ("_retrieval_", "_agent_"):
        if suffix in case_id:
            return case_id.split(suffix)[0]
    return case_id


def summarize_rag_metrics(results: List[EvalResult]) -> Dict[str, Any]:
    retrieval = [r for r in results if r.path == "retrieval"]
    agent = [r for r in results if r.path == "sync" and r.category == "rag_paraphrase"]

    def _rate(items: List[EvalResult]) -> float:
        if not items:
            return 0.0
        return round(sum(1 for r in items if r.passed) / len(items) * 100, 1)

    def _avg_mrr(items: List[EvalResult]) -> float:
        values = [r.actual.get("mrr_at_k", 0.0) for r in items if r.path == "retrieval"]
        if not values:
            return 0.0
        return round(sum(values) / len(values), 4)

    def _precision_at_1_rate(items: List[EvalResult]) -> float:
        retrieval_items = [r for r in items if r.path == "retrieval"]
        if not retrieval_items:
            return 0.0
        passed = sum(1 for r in retrieval_items if r.actual.get("precision_at_1"))
        return round(passed / len(retrieval_items) * 100, 1)

    by_group: Dict[str, Dict[str, Any]] = {}
    for r in results:
        group_key = _group_id_from_case(r.case_id)
        bucket = by_group.setdefault(
            group_key,
            {"retrieval_passed": 0, "retrieval_total": 0, "agent_passed": 0, "agent_total": 0},
        )
        if r.path == "retrieval":
            bucket["retrieval_total"] += 1
            if r.passed:
                bucket["retrieval_passed"] += 1
            if r.actual.get("precision_at_1"):
                bucket.setdefault("precision_at_1_passed", 0)
                bucket["precision_at_1_passed"] = bucket.get("precision_at_1_passed", 0) + 1
        elif r.path == "sync":
            bucket["agent_total"] += 1
            if r.passed:
                bucket["agent_passed"] += 1

    group_rates = {}
    for gid, bucket in by_group.items():
        rt = bucket["retrieval_total"]
        at = bucket["agent_total"]
        group_rates[gid] = {
            "retrieval_pass_rate": round(bucket["retrieval_passed"] / rt * 100, 1) if rt else None,
            "precision_at_1_pass_rate": round(
                bucket.get("precision_at_1_passed", 0) / rt * 100, 1
            )
            if rt
            else None,
            "agent_pass_rate": round(bucket["agent_passed"] / at * 100, 1) if at else None,
        }

    grounding_passed = sum(1 for r in agent if r.actual.get("guard_passed"))
    return {
        "retrieval_total": len(retrieval),
        "retrieval_passed": sum(1 for r in retrieval if r.passed),
        "retrieval_pass_rate": _rate(retrieval),
        "precision_at_1_pass_rate": _precision_at_1_rate(results),
        "mrr_at_k_avg": _avg_mrr(results),
        "agent_total": len(agent),
        "agent_passed": sum(1 for r in agent if r.passed),
        "agent_pass_rate": _rate(agent),
        "grounding_pass_rate": round(grounding_passed / len(agent) * 100, 1) if agent else 0.0,
        "by_group": group_rates,
    }
