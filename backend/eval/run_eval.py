"""CLI: python -m eval.run_eval [--output eval-reports]"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from eval.runner import run_eval_suite, summarize_results, write_reports


def main() -> int:
    parser = argparse.ArgumentParser(description="FinAgent V2.4 Golden Eval 报告")
    parser.add_argument(
        "--output",
        "-o",
        default="eval-reports",
        help="报告输出目录（默认 eval-reports）",
    )
    parser.add_argument(
        "--cases",
        default=None,
        help="自定义 golden_cases.yaml 路径",
    )
    args = parser.parse_args()

    cases_path = Path(args.cases) if args.cases else None
    results = run_eval_suite(cases_path)
    summary = summarize_results(results)
    paths = write_reports(results, Path(args.output))

    print(f"Eval: {summary['passed']}/{summary['total']} passed ({summary['pass_rate']}%)")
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
