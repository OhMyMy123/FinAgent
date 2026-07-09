"""V4.1.7 — 柜员 RAG Recall 基线（多 backend 配置对比）"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from eval.rag_eval import (
    DEFAULT_RAG_CASES_PATH,
    evaluate_retrieval_paraphrase,
    load_rag_paraphrase_groups,
    summarize_rag_metrics,
)
from eval.runner import EvalResult, configure_mock_mode

DEFAULT_BASELINE_PROFILES: List[Dict[str, Any]] = [
    {
        "id": "keyword",
        "label": "Keyword only",
        "env": {"RAG_BACKEND": "keyword", "RAG_RERANK_ENABLED": "false"},
    },
    {
        "id": "keyword_rerank",
        "label": "Keyword + Rerank",
        "env": {"RAG_BACKEND": "keyword", "RAG_RERANK_ENABLED": "true"},
    },
    {
        "id": "hybrid",
        "label": "Hybrid (RRF)",
        "env": {"RAG_BACKEND": "hybrid", "RAG_RERANK_ENABLED": "false"},
    },
    {
        "id": "hybrid_rerank",
        "label": "Hybrid + Rerank (recommended)",
        "env": {"RAG_BACKEND": "hybrid", "RAG_RERANK_ENABLED": "true"},
    },
]


@dataclass
class BaselineProfileResult:
    profile_id: str
    label: str
    config: Dict[str, Any]
    results: List[EvalResult] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)
    duration_ms: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "profile_id": self.profile_id,
            "label": self.label,
            "config": self.config,
            "metrics": self.metrics,
            "duration_ms": round(self.duration_ms, 2),
            "query_count": len(self.results),
        }


def apply_rag_baseline_profile(profile: Dict[str, Any]) -> None:
    """切换 RAG 配置并刷新 settings / cache。"""
    import app.agents.credit_card as cc_mod
    import app.agents.teller as teller_mod
    import app.config as config_mod
    from app.rag.retriever import clear_rag_cache

    for key, value in (profile.get("env") or {}).items():
        os.environ[str(key)] = str(value)

    s = config_mod.Settings()
    config_mod.settings = s
    cc_mod.settings = s
    teller_mod.settings = s
    clear_rag_cache()


def _resolve_profiles(profile_ids: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    if not profile_ids:
        return list(DEFAULT_BASELINE_PROFILES)
    by_id = {p["id"]: p for p in DEFAULT_BASELINE_PROFILES}
    missing = [pid for pid in profile_ids if pid not in by_id]
    if missing:
        raise ValueError(f"未知 baseline profile: {missing}")
    return [by_id[pid] for pid in profile_ids]


def run_rag_baseline_suite(
    path: Optional[Path] = None,
    *,
    mock: bool = True,
    profile_ids: Optional[List[str]] = None,
) -> List[BaselineProfileResult]:
    if mock:
        configure_mock_mode()

    groups = load_rag_paraphrase_groups(path or DEFAULT_RAG_CASES_PATH)
    profiles = _resolve_profiles(profile_ids)
    suite_results: List[BaselineProfileResult] = []

    for profile in profiles:
        started = time.perf_counter()
        apply_rag_baseline_profile(profile)
        results: List[EvalResult] = []
        for group in groups:
            results.extend(evaluate_retrieval_paraphrase(group))
        duration_ms = (time.perf_counter() - started) * 1000
        metrics = summarize_rag_metrics(results)
        avg_latency = (
            round(sum(r.duration_ms for r in results) / len(results), 2) if results else 0.0
        )
        metrics["avg_latency_ms"] = avg_latency
        suite_results.append(
            BaselineProfileResult(
                profile_id=profile["id"],
                label=profile["label"],
                config=dict(profile.get("env") or {}),
                results=results,
                metrics=metrics,
                duration_ms=duration_ms,
            )
        )
    return suite_results


def summarize_baseline(profiles: List[BaselineProfileResult]) -> Dict[str, Any]:
    rows = []
    for item in profiles:
        m = item.metrics
        rows.append(
            {
                "profile_id": item.profile_id,
                "label": item.label,
                "recall_pass_rate": m.get("retrieval_pass_rate", 0.0),
                "precision_at_1_pass_rate": m.get("precision_at_1_pass_rate", 0.0),
                "mrr_at_k_avg": m.get("mrr_at_k_avg", 0.0),
                "avg_latency_ms": m.get("avg_latency_ms", 0.0),
                "query_count": len(item.results),
            }
        )
    recommended = next((r for r in rows if r["profile_id"] == "hybrid_rerank"), rows[-1] if rows else {})
    return {
        "profile_count": len(profiles),
        "query_count_per_profile": recommended.get("query_count", 0),
        "recommended_profile": "hybrid_rerank",
        "profiles": rows,
    }


def format_baseline_markdown(
    profiles: List[BaselineProfileResult],
    summary: Dict[str, Any],
    *,
    cases_path: Optional[Path] = None,
) -> str:
    cases = cases_path or DEFAULT_RAG_CASES_PATH
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# FinAgent RAG Recall Baseline (V4.2.0)",
        "",
        f"- Generated: **{generated}**",
        f"- Dataset: `{cases}`",
        f"- Queries per profile: **{summary.get('query_count_per_profile', 0)}**",
        f"- Recommended profile: **{summary.get('recommended_profile', 'hybrid_rerank')}**",
        "",
        "## Comparison",
        "",
        "| Profile | Recall@K pass | Precision@1 | MRR@K avg | Avg latency (ms) |",
        "|---------|---------------|-------------|-----------|------------------|",
    ]
    for row in summary.get("profiles", []):
        lines.append(
            f"| {row['label']} | {row['recall_pass_rate']}% | "
            f"{row['precision_at_1_pass_rate']}% | {row['mrr_at_k_avg']} | "
            f"{row['avg_latency_ms']} |"
        )
    lines.extend(
        [
            "",
            "## Profile configs",
            "",
        ]
    )
    for item in profiles:
        lines.append(f"### `{item.profile_id}` — {item.label}")
        for key, value in item.config.items():
            lines.append(f"- `{key}={value}`")
        lines.append("")
    return "\n".join(lines)


def write_baseline_reports(
    profiles: List[BaselineProfileResult],
    output_dir: Path,
    *,
    cases_path: Optional[Path] = None,
) -> Dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    summary = summarize_baseline(profiles)
    payload = {
        "version": "4.2.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "cases_path": str(cases_path or DEFAULT_RAG_CASES_PATH),
        "summary": summary,
        "profiles": [p.to_dict() for p in profiles],
    }
    json_path = output_dir / "rag_baseline.json"
    md_path = output_dir / "rag_baseline.md"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(
        format_baseline_markdown(profiles, summary, cases_path=cases_path),
        encoding="utf-8",
    )
    return {"json": json_path, "markdown": md_path}
