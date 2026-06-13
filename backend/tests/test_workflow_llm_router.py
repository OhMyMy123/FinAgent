"""V3.6 — LLM 工作流意图分类路由测试"""

from unittest.mock import MagicMock, patch

import pytest

from app.workflows.llm_router import (
    classify_workflow_llm,
    clear_workflow_router_llm_cache,
    resolve_workflow,
)
from app.workflows.registry import load_workflows, resolve_workflow_by_keywords


@pytest.fixture(autouse=True)
def reload_workflows():
    load_workflows(force=True)
    clear_workflow_router_llm_cache()
    yield
    clear_workflow_router_llm_cache()


@pytest.fixture
def llm_mode(monkeypatch):
    monkeypatch.delenv("MOCK_AGENT", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    import app.config as config_mod

    s = config_mod.Settings()
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    clear_workflow_router_llm_cache()
    yield
    clear_workflow_router_llm_cache()


def test_keywords_still_work_in_mock_mode(mock_mode):
    assert resolve_workflow("这月账单有没有异常消费？", "credit_card") == "anomaly_detection"
    assert resolve_workflow("查2026-05账单", "credit_card") is None


def test_llm_routes_paraphrased_installment(llm_mode):
    mock_llm = MagicMock()
    mock_llm.invoke.return_value = MagicMock(
        content='{"workflow_id": "installment_plan", "reason": "用户想分期"}'
    )
    msg = "苹果那笔3999想分成6期还"
    assert resolve_workflow_by_keywords(msg, "credit_card") is None

    with patch("app.workflows.llm_router._get_router_llm", return_value=mock_llm):
        assert resolve_workflow(msg, "credit_card", "router-test") == "installment_plan"
    mock_llm.invoke.assert_called_once()


def test_llm_returns_null_for_simple_bill(llm_mode):
    mock_llm = MagicMock()
    mock_llm.invoke.return_value = MagicMock(
        content='{"workflow_id": null, "reason": "仅查账"}'
    )
    with patch("app.workflows.llm_router._get_router_llm", return_value=mock_llm):
        assert resolve_workflow("帮我查一下5月账单总额", "credit_card") is None


def test_llm_invalid_json_falls_back_to_keywords(llm_mode):
    mock_llm = MagicMock()
    mock_llm.invoke.return_value = MagicMock(content="not json")
    msg = "这月账单有没有异常消费？"
    with patch("app.workflows.llm_router._get_router_llm", return_value=mock_llm):
        assert resolve_workflow(msg, "credit_card") == "anomaly_detection"


def test_classify_workflow_llm_parses_fenced_json(llm_mode):
    mock_llm = MagicMock()
    mock_llm.invoke.return_value = MagicMock(
        content='```json\n{"workflow_id": "due_date_change", "reason": "调整还款日"}\n```'
    )
    with patch("app.workflows.llm_router._get_router_llm", return_value=mock_llm):
        assert (
            classify_workflow_llm("账单日能不能改到20号", "credit_card", "t1")
            == "due_date_change"
        )
