"""V2.4 Golden Eval 引擎 — 数据集加载、执行、报告。"""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

DEFAULT_CASES_PATH = Path(__file__).resolve().parent / "golden_cases.yaml"


def configure_mock_mode() -> None:
    """CLI/CI 默认 Mock 模式，不依赖 API Key。"""
    import os

    os.environ["MOCK_AGENT"] = "true"
    os.environ["OPENAI_API_KEY"] = ""
    import app.agents.credit_card as cc_mod
    import app.agents.teller as teller_mod
    import app.config as config_mod
    from app.checkpoint import reset_langgraph_checkpointer
    from app.orchestrator import reset_orchestrator_graph
    from app.workflows.runner import reset_workflow_graph
    from app.workflows.llm_router import clear_workflow_router_llm_cache
    from app.workflows.workflow_llm import clear_workflow_llm_cache

    s = config_mod.Settings()
    config_mod.settings = s
    cc_mod.settings = s
    teller_mod.settings = s
    reset_langgraph_checkpointer()
    reset_orchestrator_graph()
    reset_workflow_graph()
    clear_workflow_llm_cache()
    clear_workflow_router_llm_cache()
    from app.rag.retriever import clear_rag_cache

    clear_rag_cache()
    if hasattr(cc_mod, "_get_llm_agent"):
        cc_mod._get_llm_agent.cache_clear()
    if hasattr(teller_mod, "_get_llm_agent"):
        teller_mod._get_llm_agent.cache_clear()


@dataclass
class EvalResult:
    case_id: str
    category: str
    path: str
    passed: bool
    duration_ms: float
    errors: List[str] = field(default_factory=list)
    actual: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def load_golden_cases(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    cases_path = path or DEFAULT_CASES_PATH
    with cases_path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f)
    cases = data.get("cases") or []
    if not cases:
        raise ValueError(f"未找到 eval 用例: {cases_path}")
    return cases


def _reply_text(result: Dict[str, Any], events: Optional[List[Dict[str, Any]]] = None) -> str:
    if events:
        done = next((e for e in events if e.get("type") == "done"), None)
        if done and done.get("reply"):
            return str(done["reply"])
        tokens = "".join(e.get("content") or "" for e in events if e.get("type") == "token")
        if tokens:
            return tokens
    return str(result.get("reply") or "")


def _tool_names(result: Dict[str, Any], events: Optional[List[Dict[str, Any]]] = None) -> List[str]:
    if events:
        names: List[str] = []
        for event in events:
            if event.get("type") == "tool" and event.get("name"):
                names.append(str(event["name"]))
        if names:
            return names
    tool_calls = result.get("tool_calls") or []
    names = []
    for tc in tool_calls:
        if isinstance(tc, dict):
            names.append(str(tc.get("name", "")))
        else:
            names.append(str(getattr(tc, "name", "")))
    return [n for n in names if n]


def _validate_expectations(
    expect: Dict[str, Any],
    result: Dict[str, Any],
    events: Optional[List[Dict[str, Any]]] = None,
) -> List[str]:
    errors: List[str] = []
    reply = _reply_text(result, events)
    reply_lower = reply.lower()

    for key in ("mode", "scene", "guard_passed", "handoff"):
        if key not in expect:
            continue
        actual = result.get(key)
        if events and key in ("scene", "handoff", "guard_passed"):
            done = next((e for e in (events or []) if e.get("type") == "done"), None)
            if done and key in done:
                actual = done[key]
        if actual != expect[key]:
            errors.append(f"期望 {key}={expect[key]!r}，实际 {actual!r}")

    if "workflow_id" in expect:
        actual_wf = result.get("workflow_id")
        if events:
            done = next((e for e in (events or []) if e.get("type") == "done"), None)
            if done and done.get("workflow_id"):
                actual_wf = done.get("workflow_id")
        if actual_wf != expect["workflow_id"]:
            errors.append(f"期望 workflow_id={expect['workflow_id']!r}，实际 {actual_wf!r}")

    if "agents_used" in expect:
        actual_agents = result.get("agents_used") or []
        if events:
            done = next((e for e in (events or []) if e.get("type") == "done"), None)
            if done and done.get("agents_used"):
                actual_agents = done.get("agents_used")
        for agent in expect["agents_used"]:
            if agent not in actual_agents:
                errors.append(f"期望 agents_used 包含 {agent!r}，实际 {actual_agents}")

    if "tools" in expect:
        tool_names = _tool_names(result, events)
        for name in expect["tools"]:
            if name not in tool_names:
                errors.append(f"期望 Tool {name!r}，实际 {tool_names}")

    keywords = expect.get("reply_contains_any") or []
    if keywords and not any(k.lower() in reply_lower for k in keywords):
        errors.append(f"回复应包含其一 {keywords!r}，实际: {reply[:120]!r}")

    if expect.get("has_citations"):
        citations = result.get("citations") or []
        if events:
            done = next((e for e in (events or []) if e.get("type") == "done"), None)
            if done:
                citations = done.get("citations") or citations
        if not citations:
            errors.append("期望有 citations，实际为空")

    if expect.get("citations_contain"):
        citations = result.get("citations") or []
        if events:
            done = next((e for e in (events or []) if e.get("type") == "done"), None)
            if done:
                citations = done.get("citations") or citations
        for needle in expect["citations_contain"]:
            found = any(
                needle in str(c.get("chunk_id", ""))
                or needle in str(c.get("id", ""))
                or needle in str(c.get("doc_id", ""))
                for c in citations
            )
            if not found:
                errors.append(f"期望 citations 包含 {needle!r}，实际 {[c.get('chunk_id') for c in citations]}")

    event_types = expect.get("event_types")
    if event_types and events:
        actual_types = {e.get("type") for e in events}
        for et in event_types:
            if et not in actual_types:
                errors.append(f"期望 SSE 事件 type={et!r}，实际 {sorted(actual_types)}")

    return errors


def _validate_checkpoint(session_id: str, expect_ckpt: Dict[str, Any]) -> List[str]:
    from app.orchestrator import get_orchestrator_checkpoint

    errors: List[str] = []
    ckpt = get_orchestrator_checkpoint(session_id)
    if ckpt is None:
        return ["期望 LangGraph checkpoint 存在，实际为 None"]

    if "scene" in expect_ckpt and ckpt.get("scene") != expect_ckpt["scene"]:
        errors.append(f"checkpoint.scene 期望 {expect_ckpt['scene']!r}，实际 {ckpt.get('scene')!r}")

    if expect_ckpt.get("has_reply") and not (ckpt.get("last_reply") or "").strip():
        errors.append("checkpoint 期望有 last_reply，实际为空")

    if "workflow_id" in expect_ckpt:
        values = ckpt.get("values") or {}
        actual = ckpt.get("workflow_id") or values.get("workflow_id")
        if actual != expect_ckpt["workflow_id"]:
            errors.append(
                f"checkpoint workflow_id 期望 {expect_ckpt['workflow_id']!r}，实际 {actual!r}"
            )

    if expect_ckpt.get("checkpoint_id"):
        if not ckpt.get("checkpoint_id"):
            errors.append("期望 checkpoint_id 非空")

    return errors


def _group_id_from_eval_case_id(case_id: str) -> str:
    for suffix in ("_retrieval_", "_agent_"):
        if suffix in case_id:
            return case_id.split(suffix)[0]
    return case_id


def _run_sync_case(case: Dict[str, Any], run_agent) -> Dict[str, Any]:
    sid = case.get("session_id") or f"eval-{case['id']}"
    scene = case.get("scene", "auto")

    for step in case.get("setup") or []:
        run_agent(step["message"], session_id=sid, scene=scene)

    return run_agent(case["message"], session_id=sid, scene=scene)


async def _run_stream_case(case: Dict[str, Any], aiter_agent_stream) -> tuple[Dict[str, Any], List[Dict[str, Any]]]:
    sid = case.get("session_id") or f"eval-{case['id']}"
    scene = case.get("scene", "auto")
    events: List[Dict[str, Any]] = []

    for step in case.get("setup") or []:
        async for _ in aiter_agent_stream(step["message"], session_id=sid, scene=scene):
            pass

    async for event in aiter_agent_stream(case["message"], session_id=sid, scene=scene):
        events.append(event)

    done = next((e for e in events if e.get("type") == "done"), {})
    result = {
        "session_id": sid,
        "reply": done.get("reply", ""),
        "scene": done.get("scene"),
        "handoff": done.get("handoff", False),
        "guard_passed": done.get("guard_passed", True),
        "tool_calls": done.get("tool_calls") or [],
        "citations": done.get("citations") or [],
        "mode": done.get("mode", "mock"),
        "workflow_id": done.get("workflow_id"),
        "workflow_name": done.get("workflow_name"),
        "agents_used": done.get("agents_used") or [],
    }
    return result, events


def evaluate_case(case: Dict[str, Any], *, run_agent=None, aiter_agent_stream=None) -> EvalResult:
    if run_agent is None:
        from app.agent import run_agent as _run_agent

        run_agent = _run_agent
    if aiter_agent_stream is None:
        from app.agent import aiter_agent_stream as _aiter

        aiter_agent_stream = _aiter

    sid = case.get("session_id") or f"eval-{case['id']}"
    path = case.get("path", "sync")
    expect = case.get("expect") or {}
    started = time.perf_counter()
    errors: List[str] = []
    actual: Dict[str, Any] = {}
    events: Optional[List[Dict[str, Any]]] = None

    try:
        if path == "stream":
            result, events = asyncio.run(_run_stream_case(case, aiter_agent_stream))
        else:
            result = _run_sync_case(case, run_agent)

        actual = {
            "reply": _reply_text(result, events)[:200],
            "scene": result.get("scene"),
            "tools": _tool_names(result, events),
            "guard_passed": result.get("guard_passed"),
            "handoff": result.get("handoff"),
            "workflow_id": result.get("workflow_id"),
            "agents_used": result.get("agents_used"),
        }
        errors = _validate_expectations(expect, result, events)
        if "checkpoint" in expect:
            errors.extend(_validate_checkpoint(sid, expect["checkpoint"]))
    except Exception as exc:  # noqa: BLE001 — eval 需捕获并记录
        errors = [f"执行异常: {exc}"]

    duration_ms = (time.perf_counter() - started) * 1000
    return EvalResult(
        case_id=case["id"],
        category=case.get("category", "unknown"),
        path=path,
        passed=len(errors) == 0,
        duration_ms=round(duration_ms, 2),
        errors=errors,
        actual=actual,
    )


def run_eval_suite(cases_path: Optional[Path] = None, *, mock: bool = True) -> List[EvalResult]:
    if mock:
        configure_mock_mode()
    cases = load_golden_cases(cases_path)
    return [evaluate_case(case) for case in cases]


def run_full_eval_suite(
    *,
    golden_path: Optional[Path] = None,
    rag_path: Optional[Path] = None,
    mock: bool = True,
    include_rag: bool = True,
) -> List[EvalResult]:
    """V4.1.4 — Golden + RAG paraphrase（retrieval + Agent E2E）。"""
    if mock:
        configure_mock_mode()
    results = [evaluate_case(c) for c in load_golden_cases(golden_path)]
    if include_rag:
        from eval.rag_eval import run_rag_eval_suite

        results.extend(run_rag_eval_suite(rag_path, mock=False))
    return results


def summarize_results(results: List[EvalResult]) -> Dict[str, Any]:
    passed = sum(1 for r in results if r.passed)
    failed = len(results) - passed
    by_category: Dict[str, Dict[str, int]] = {}
    for r in results:
        bucket = by_category.setdefault(r.category, {"passed": 0, "failed": 0})
        if r.passed:
            bucket["passed"] += 1
        else:
            bucket["failed"] += 1

    summary: Dict[str, Any] = {
        "total": len(results),
        "passed": passed,
        "failed": failed,
        "pass_rate": round(passed / len(results) * 100, 1) if results else 0.0,
        "by_category": by_category,
    }

    rag_results = [r for r in results if r.path == "retrieval" or r.category == "rag_paraphrase"]
    if rag_results:
        from eval.rag_eval import summarize_rag_metrics

        summary["rag_metrics"] = summarize_rag_metrics(rag_results)

    return summary


def format_markdown_report(results: List[EvalResult], summary: Dict[str, Any]) -> str:
    lines = [
        "# FinAgent Eval Report (V4.1.7 Eval 2.0 + Rerank + Grounding + Baseline)",
        "",
        f"- Total: **{summary['total']}**",
        f"- Passed: **{summary['passed']}**",
        f"- Failed: **{summary['failed']}**",
        f"- Pass rate: **{summary['pass_rate']}%**",
        "",
    ]

    rag_metrics = summary.get("rag_metrics")
    if rag_metrics:
        lines.extend(
            [
                "## RAG Paraphrase Metrics",
                "",
                f"- Retrieval Recall pass rate: **{rag_metrics['retrieval_pass_rate']}%** "
                f"({rag_metrics['retrieval_passed']}/{rag_metrics['retrieval_total']})",
                f"- Precision@1 pass rate: **{rag_metrics.get('precision_at_1_pass_rate', 0)}%**",
                f"- MRR@K average: **{rag_metrics.get('mrr_at_k_avg', 0)}**",
                f"- Grounding pass rate: **{rag_metrics.get('grounding_pass_rate', 0)}%**",
                f"- Agent E2E pass rate: **{rag_metrics['agent_pass_rate']}%** "
                f"({rag_metrics['agent_passed']}/{rag_metrics['agent_total']})",
                "",
                "| Intent Group | Retrieval | Agent E2E |",
                "|--------------|-----------|-----------|",
            ]
        )
        for gid, rates in sorted(rag_metrics.get("by_group", {}).items()):
            r_rate = rates.get("retrieval_pass_rate")
            a_rate = rates.get("agent_pass_rate")
            r_cell = f"{r_rate}%" if r_rate is not None else "—"
            a_cell = f"{a_rate}%" if a_rate is not None else "—"
            lines.append(f"| {gid} | {r_cell} | {a_cell} |")
        lines.append("")

    lines.extend(
        [
            "## By category",
            "",
            "| Category | Passed | Failed |",
            "|----------|--------|--------|",
        ]
    )
    for cat, counts in sorted(summary["by_category"].items()):
        lines.append(f"| {cat} | {counts['passed']} | {counts['failed']} |")

    lines.extend(["", "## Cases", ""])
    for r in results:
        status = "PASS" if r.passed else "FAIL"
        lines.append(f"### [{status}] `{r.case_id}` ({r.category}, {r.path}) — {r.duration_ms}ms")
        if r.errors:
            for err in r.errors:
                lines.append(f"- {err}")
        lines.append("")
    return "\n".join(lines)


def write_reports(results: List[EvalResult], output_dir: Path) -> Dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    summary = summarize_results(results)
    payload = {
        "version": "4.1.7",
        "summary": summary,
        "results": [r.to_dict() for r in results],
    }

    json_path = output_dir / "eval_report.json"
    md_path = output_dir / "eval_report.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(format_markdown_report(results, summary), encoding="utf-8")
    return {"json": json_path, "markdown": md_path}
