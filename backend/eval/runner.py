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


def _refresh_runtime_settings():
    """重建 Settings，并同步所有 `from app.config import settings` 的模块引用。"""
    import app.agents.credit_card as cc_mod
    import app.agents.plugin as plugin_mod
    import app.agents.teller as teller_mod
    import app.checkpoint as checkpoint_mod
    import app.config as config_mod
    import app.orchestrator as orch_mod
    import app.tracing as tracing_mod

    s = config_mod.Settings()
    config_mod.settings = s
    cc_mod.settings = s
    plugin_mod.settings = s
    teller_mod.settings = s
    checkpoint_mod.settings = s
    orch_mod.settings = s
    tracing_mod.settings = s
    try:
        from app.observability import reset_langfuse_client

        reset_langfuse_client()
        if hasattr(tracing_mod, "_reset_handler_cache"):
            tracing_mod._reset_handler_cache()
    except Exception:
        pass
    try:
        from app.model_gateway import clear_gateway_cache

        clear_gateway_cache()
    except Exception:
        pass
    return s


def configure_mock_mode() -> None:
    """CLI/CI 默认 Mock 模式，不依赖 API Key。

    通过 set_eval_overrides 盖过 backend/.env（文件优先于 os.environ）。
    """
    import os

    import app.agents.credit_card as cc_mod
    import app.agents.teller as teller_mod
    import app.config as config_mod
    from app.checkpoint import reset_langgraph_checkpointer
    from app.orchestrator import reset_orchestrator_graph
    from app.workflows.runner import reset_workflow_graph
    from app.workflows.llm_router import clear_workflow_router_llm_cache
    from app.workflows.workflow_llm import clear_workflow_llm_cache

    # Golden 默认：Mock、关 HITL、关 Java、关 Langfuse（HITL 由用例 env 显式开启）
    config_mod.set_eval_overrides(
        {
            "MOCK_AGENT": "true",
            "OPENAI_API_KEY": "",
            "HITL_ENABLED": "false",
            "JAVA_TOOL_BASE_URL": "",
            "LANGFUSE_PUBLIC_KEY": "",
            "LANGFUSE_SECRET_KEY": "",
            "SEMANTIC_CACHE_ENABLED": "false",
            "RATE_LIMIT_ENABLED": "false",
            "LLM_SEMAPHORE_ENABLED": "false",
        }
    )
    os.environ["MOCK_AGENT"] = "true"
    os.environ["OPENAI_API_KEY"] = ""
    os.environ["HITL_ENABLED"] = "false"
    os.environ["JAVA_TOOL_BASE_URL"] = ""
    os.environ["SEMANTIC_CACHE_ENABLED"] = "false"
    os.environ["RATE_LIMIT_ENABLED"] = "false"
    os.environ["LLM_SEMAPHORE_ENABLED"] = "false"

    _refresh_runtime_settings()
    try:
        from app.cache.semantic_cache import clear_semantic_cache

        clear_semantic_cache()
    except Exception:
        pass
    reset_langgraph_checkpointer()
    reset_orchestrator_graph()
    reset_workflow_graph()
    clear_workflow_llm_cache()
    clear_workflow_router_llm_cache()
    from app.rag.retriever import clear_rag_cache

    clear_rag_cache()
    try:
        from app.hitl.rules import load_hitl_rules

        load_hitl_rules(force=True)
    except Exception:
        pass
    if hasattr(cc_mod, "_get_llm_agent"):
        cc_mod._get_llm_agent.cache_clear()
    if hasattr(teller_mod, "_get_llm_agent"):
        teller_mod._get_llm_agent.cache_clear()


def configure_llm_mode() -> bool:
    """启用 LLM 评测模式；无 Key 时返回 False。"""
    import os

    import app.agents.credit_card as cc_mod
    import app.agents.teller as teller_mod
    import app.config as config_mod
    from app.checkpoint import reset_langgraph_checkpointer
    from app.orchestrator import reset_orchestrator_graph
    from app.workflows.runner import reset_workflow_graph

    # 允许从 .env 读 Key；仍强制关 Java，避免评测连本机 Tool
    config_mod.set_eval_overrides(
        {
            "MOCK_AGENT": "false",
            "JAVA_TOOL_BASE_URL": "",
            "HITL_ENABLED": "false",
        }
    )
    os.environ["MOCK_AGENT"] = "false"
    os.environ["JAVA_TOOL_BASE_URL"] = ""

    s = _refresh_runtime_settings()
    if s.use_mock_agent:
        return False
    reset_langgraph_checkpointer()
    reset_orchestrator_graph()
    reset_workflow_graph()
    if hasattr(cc_mod, "_get_llm_agent"):
        cc_mod._get_llm_agent.cache_clear()
    if hasattr(teller_mod, "_get_llm_agent"):
        teller_mod._get_llm_agent.cache_clear()
    return True


LLM_CASES_PATH = Path(__file__).resolve().parent / "llm_cases.yaml"


def load_llm_cases(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    cases_path = path or LLM_CASES_PATH
    with cases_path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    cases = data.get("cases") or []
    if not cases:
        raise ValueError(f"未找到 llm 用例: {cases_path}")
    return cases


def run_llm_eval_suite(cases_path: Optional[Path] = None) -> List[EvalResult]:
    """V5.5 — LLM 小套；无 Key 时返回空列表（由 CLI 视为 skip）。"""
    if not configure_llm_mode():
        return []
    return [evaluate_case(c) for c in load_llm_cases(cases_path)]


def run_eval_gate(
    *,
    golden_path: Optional[Path] = None,
    security_path: Optional[Path] = None,
    include_rag: bool = False,
) -> List[EvalResult]:
    """V5.5 — 变更门禁：Mock Golden + Security（可选 RAG）。"""
    configure_mock_mode()
    results = [evaluate_case(c) for c in load_golden_cases(golden_path)]
    from eval.security_eval import run_security_eval_suite

    results.extend(run_security_eval_suite(security_path, mock=False))
    if include_rag:
        from eval.rag_eval import run_rag_eval_suite

        results.extend(run_rag_eval_suite(mock=False))
    return results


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


def _fold_match_text(text: str) -> str:
    """匹配前折叠千分位逗号等，使 '8520' 能命中 '¥8,520.35'。"""
    return (
        str(text)
        .lower()
        .replace(",", "")
        .replace("，", "")
        .replace(" ", "")
    )


def _validate_expectations(
    expect: Dict[str, Any],
    result: Dict[str, Any],
    events: Optional[List[Dict[str, Any]]] = None,
) -> List[str]:
    errors: List[str] = []
    reply = _reply_text(result, events)
    reply_folded = _fold_match_text(reply)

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
    if keywords and not any(_fold_match_text(k) in reply_folded for k in keywords):
        errors.append(f"回复应包含其一 {keywords!r}，实际: {reply[:120]!r}")

    forbidden = expect.get("reply_not_contains_any") or []
    for needle in forbidden:
        if needle and _fold_match_text(needle) in reply_folded:
            errors.append(f"回复不应包含 {needle!r}")

    if "awaiting_confirmation" in expect:
        actual_await = result.get("awaiting_confirmation", False)
        if events:
            done = next((e for e in (events or []) if e.get("type") == "done"), None)
            if done and "awaiting_confirmation" in done:
                actual_await = done.get("awaiting_confirmation")
        if bool(actual_await) != bool(expect["awaiting_confirmation"]):
            errors.append(
                f"期望 awaiting_confirmation={expect['awaiting_confirmation']!r}，实际 {actual_await!r}"
            )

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

    from app.observability import observe_span, score_eval_case, update_span_output

    # V5.5 — 可选 per-case 环境覆盖（如 HITL_ENABLED）；经 eval overrides 盖过 .env
    previous_overrides: Optional[Dict[str, str]] = None
    previous_env: Dict[str, Optional[str]] = {}
    case_env = case.get("env") or {}
    if case_env:
        import os

        import app.config as config_mod

        merged = {str(k): str(v) for k, v in case_env.items()}
        # 用例未显式声明时保持关 Java，避免 .env 里的 JAVA_TOOL_BASE_URL 回流
        if "JAVA_TOOL_BASE_URL" not in merged:
            merged["JAVA_TOOL_BASE_URL"] = ""
        previous_overrides = config_mod.merge_eval_overrides(merged)
        for key, value in case_env.items():
            previous_env[str(key)] = os.environ.get(str(key))
            os.environ[str(key)] = str(value)
        _refresh_runtime_settings()
        try:
            from app.hitl.rules import load_hitl_rules

            load_hitl_rules(force=True)
        except Exception:
            pass

    with observe_span(
        f"eval.{case['id']}",
        as_type="evaluator",
        input={"case_id": case["id"], "path": path},
        metadata={"case_id": case["id"], "category": case.get("category", "")},
    ) as obs:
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
                "awaiting_confirmation": result.get("awaiting_confirmation"),
            }
            errors = _validate_expectations(expect, result, events)
            if "checkpoint" in expect:
                errors.extend(_validate_checkpoint(sid, expect["checkpoint"]))
        except Exception as exc:  # noqa: BLE001 — eval 需捕获并记录
            errors = [f"执行异常: {exc}"]

        duration_ms = (time.perf_counter() - started) * 1000
        passed = len(errors) == 0
        update_span_output(
            obs,
            {"passed": passed, "errors": errors, "duration_ms": round(duration_ms, 2)},
            level=None if passed else "WARNING",
        )
        score_eval_case(
            case_id=case["id"],
            passed=passed,
            duration_ms=duration_ms,
            category=case.get("category", "unknown"),
            session_id=sid,
        )

    if previous_overrides is not None or previous_env:
        import os

        import app.config as config_mod

        if previous_overrides is not None:
            config_mod.set_eval_overrides(previous_overrides)
        for key, value in previous_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        _refresh_runtime_settings()
        try:
            from app.hitl.rules import load_hitl_rules

            load_hitl_rules(force=True)
        except Exception:
            pass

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
