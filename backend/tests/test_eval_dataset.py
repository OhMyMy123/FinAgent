"""V2.4 — YAML Golden Eval 数据集（pytest 参数化）"""

import pytest

from app.session_store import clear_session
from eval.runner import evaluate_case, load_golden_cases, summarize_results


def _case_ids(case):
    return case["id"]


@pytest.fixture(scope="module")
def golden_cases():
    return load_golden_cases()


@pytest.mark.eval
@pytest.mark.parametrize("case", load_golden_cases(), ids=_case_ids)
def test_golden_dataset(case, mock_mode):
    result = evaluate_case(case)
    assert result.passed, f"{case['id']}: {result.errors}; actual={result.actual}"
    sid = case.get("session_id") or f"eval-{case['id']}"
    clear_session(sid)


def test_golden_dataset_summary(golden_cases):
    """元测试：数据集结构完整。"""
    assert len(golden_cases) >= 15
    categories = {c.get("category") for c in golden_cases}
    assert "stream" in categories
    assert "guard" in categories
    assert "wealth" in categories
    assert "workflow" in categories


def test_eval_suite_pass_rate(mock_mode):
    results = [evaluate_case(c) for c in load_golden_cases()]
    summary = summarize_results(results)
    assert summary["failed"] == 0, [
        (r.case_id, r.errors) for r in results if not r.passed
    ]
