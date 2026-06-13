"""V3.3+ — 工作流 LLM 步骤测试"""

from unittest.mock import MagicMock, patch

import pytest

from app.workflows.workflow_llm import run_llm_workflow_steps


@pytest.fixture
def llm_mode(monkeypatch):
    monkeypatch.delenv("MOCK_AGENT", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    import app.config as config_mod

    s = config_mod.Settings()
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    from app.workflows.workflow_llm import clear_workflow_llm_cache

    clear_workflow_llm_cache()
    yield
    clear_workflow_llm_cache()


def test_llm_workflow_runs_each_agent_step(llm_mode):
    mock_llm = MagicMock()
    mock_llm.invoke.side_effect = [
        MagicMock(content="已查询账单"),
        MagicMock(content="发现境外交易需留意"),
        MagicMock(content="【报告】发现境外交易需留意。以上信息仅供参考，具体以账单为准。"),
    ]

    with patch("app.workflows.workflow_llm._get_llm", return_value=mock_llm):
        reply = run_llm_workflow_steps(
            "anomaly_detection",
            "这月有没有异常消费",
            "llm-wf-test",
            ["bill_fetcher", "anomaly_analyzer", "report_writer"],
            {"month": "2026-05", "flagged_transactions": []},
        )

    assert mock_llm.invoke.call_count == 3
    assert "以上信息仅供参考" in reply
