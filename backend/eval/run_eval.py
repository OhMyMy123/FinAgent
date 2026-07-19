"""CLI: python -m eval.run_eval [--suite golden|rag|full|baseline|security|llm|gate]"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from eval.runner import (
    run_eval_gate,
    run_eval_suite,
    run_full_eval_suite,
    run_llm_eval_suite,
    summarize_results,
    write_reports,
)
from eval.rag_eval import run_rag_eval_suite
from eval.rag_baseline import run_rag_baseline_suite, summarize_baseline, write_baseline_reports
from eval.security_eval import run_security_eval_suite


def main() -> int:
    parser = argparse.ArgumentParser(
        description="FinAgent Eval（V5.5：golden/rag/security/llm/gate）"
    )
    parser.add_argument(
        "--output",
        "-o",
        default="eval-reports",
        help="报告输出目录（默认 eval-reports）",
    )
    parser.add_argument("--cases", default=None, help="自定义 golden_cases.yaml")
    parser.add_argument("--rag-cases", default=None, help="自定义 rag paraphrase yaml")
    parser.add_argument("--security-cases", default=None, help="自定义 security_redteam.yaml")
    parser.add_argument("--llm-cases", default=None, help="自定义 llm_cases.yaml")
    parser.add_argument(
        "--suite",
        choices=("golden", "rag", "full", "baseline", "security", "llm", "gate"),
        default="full",
        help="评估范围（默认 full）；gate=golden+security 门禁",
    )
    args = parser.parse_args()

    golden_path = Path(args.cases) if args.cases else None
    rag_path = Path(args.rag_cases) if args.rag_cases else None
    security_path = Path(args.security_cases) if args.security_cases else None
    llm_path = Path(args.llm_cases) if args.llm_cases else None

    if args.suite == "baseline":
        profiles = run_rag_baseline_suite(rag_path)
        summary = summarize_baseline(profiles)
        paths = write_baseline_reports(profiles, Path(args.output), cases_path=rag_path)
        print("RAG Recall Baseline (V4.1.7):")
        for row in summary["profiles"]:
            print(
                f"  {row['label']}: Recall {row['recall_pass_rate']}% | "
                f"P@1 {row['precision_at_1_pass_rate']}% | MRR {row['mrr_at_k_avg']} | "
                f"latency {row['avg_latency_ms']}ms"
            )
        print(f"JSON: {paths['json']}")
        print(f"Markdown: {paths['markdown']}")
        return 0

    if args.suite == "golden":
        results = run_eval_suite(golden_path)
    elif args.suite == "rag":
        results = run_rag_eval_suite(rag_path)
    elif args.suite == "security":
        results = run_security_eval_suite(security_path)
    elif args.suite == "llm":
        results = run_llm_eval_suite(llm_path)
        if not results:
            print("LLM suite skipped: 未配置 OPENAI_API_KEY 或仍处于 Mock 模式")
            return 0
    elif args.suite == "gate":
        results = run_eval_gate(golden_path=golden_path, security_path=security_path)
    else:
        results = run_full_eval_suite(golden_path=golden_path, rag_path=rag_path)

    summary = summarize_results(results)
    paths = write_reports(results, Path(args.output))

    print(f"Eval ({args.suite}): {summary['passed']}/{summary['total']} passed ({summary['pass_rate']}%)")
    if summary.get("rag_metrics"):
        rm = summary["rag_metrics"]
        print(
            f"  RAG retrieval: {rm['retrieval_passed']}/{rm['retrieval_total']} ({rm['retrieval_pass_rate']}%)"
        )
        print(f"  RAG Precision@1: {rm.get('precision_at_1_pass_rate', 0)}%")
        print(f"  RAG MRR@K avg: {rm.get('mrr_at_k_avg', 0)}")
        print(f"  RAG agent E2E: {rm['agent_passed']}/{rm['agent_total']} ({rm['agent_pass_rate']}%)")
        print(f"  RAG Grounding: {rm.get('grounding_pass_rate', 0)}%")
    print(f"JSON: {paths['json']}")
    print(f"Markdown: {paths['markdown']}")

    if summary["failed"]:
        for r in results:
            if not r.passed:
                err = "; ".join(r.errors).encode("ascii", errors="backslashreplace").decode("ascii")
                print(f"  FAIL {r.case_id}: {err}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
