"""V3.5 — 工作流 YAML 插件化测试"""

import pytest

from app.workflows.registry import get_agent_plugin, get_workflow, get_workflow_agent, load_workflows, resolve_workflow_by_keywords
from app.workflows.runner import reset_workflow_graph, run_workflow


@pytest.fixture(autouse=True)
def reload_workflows():
    load_workflows(force=True)
    reset_workflow_graph()
    yield
    reset_workflow_graph()


def test_agent_plugins_loaded_from_yaml():
    plugin = get_agent_plugin("bill_fetcher")
    assert plugin is not None
    assert plugin.tools[0].tool == "get_bill_summary"
    assert "derive_month" in plugin.preprocess
    assert "bill_fetcher" in plugin.system_prompt


def test_workflow_agent_merges_override():
    agent = get_workflow_agent("anomaly_detection", "report_writer")
    assert agent.is_final is True
    assert len(agent.mock_templates) == 2


def test_resolve_workflow_uses_yaml_priority():
    assert resolve_workflow_by_keywords("还款日能改到15号吗？", "credit_card") == "due_date_change"
    assert resolve_workflow_by_keywords("京东那笔3999的消费想分6期", "credit_card") == "installment_plan"
    assert resolve_workflow_by_keywords("这月账单有没有异常消费？", "credit_card") == "anomaly_detection"


def test_new_workflow_only_needs_yaml_config(mock_mode):
    """验证 agent_plugins + workflows 配置即可运行，无需新增 Python node。"""
    wf = get_workflow("installment_plan")
    assert wf is not None
    assert wf.route_priority == 20
    result = run_workflow("installment_plan", "京东那笔3999的消费想分6期", "yaml-plugin-demo")
    assert "分期方案" in result["reply"]
    assert result["agents_used"] == [
        "transaction_finder",
        "installment_calculator",
        "recommendation_advisor",
    ]
