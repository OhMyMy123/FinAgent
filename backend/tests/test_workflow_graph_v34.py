"""V3.4 — 多节点 LangGraph 工作流测试"""

from unittest.mock import patch

import pytest

from app.checkpoint import get_workflow_thread_checkpoint, reset_langgraph_checkpointer
from app.session_store import clear_session
from app.workflows.graph_builder import get_workflow_graph, reset_workflow_graphs
from app.workflows.registry import load_workflows
from app.workflows.runner import reset_workflow_graph, run_workflow


@pytest.fixture(autouse=True)
def reset_graph_state():
    load_workflows(force=True)
    reset_workflow_graph()
    reset_workflow_graphs()
    reset_langgraph_checkpointer()
    yield
    reset_workflow_graph()
    reset_workflow_graphs()
    reset_langgraph_checkpointer()


def test_workflow_graph_has_one_node_per_agent():
    graph = get_workflow_graph("anomaly_detection")
    node_names = set(graph.get_graph().nodes.keys())
    assert {"bill_fetcher", "anomaly_analyzer", "report_writer"}.issubset(node_names)


@pytest.mark.integration
def test_workflow_checkpoint_records_each_agent(mock_mode):
    sid = "wf-graph-nodes"
    clear_session(sid)
    run_workflow("anomaly_detection", "这月账单有没有异常消费？", sid)

    ckpt = get_workflow_thread_checkpoint(sid)
    assert ckpt is not None
    assert ckpt["workflow_id"] == "anomaly_detection"
    assert ckpt["current_agent"] == "report_writer"
    assert ckpt["agents_completed"] == [
        "bill_fetcher",
        "anomaly_analyzer",
        "report_writer",
    ]
    assert "异常消费分析报告" in (ckpt["last_reply"] or "")
    clear_session(sid)


@pytest.mark.integration
def test_workflow_early_exit_skips_remaining_nodes(mock_mode):
    sid = "wf-graph-exit"
    clear_session(sid)
    with patch.dict(
        "app.tools.registry.TOOL_REGISTRY",
        {"list_transactions": lambda **kw: {"transactions": [], "count": 0}},
    ):
        result = run_workflow("installment_plan", "京东那笔想分6期", sid)
    assert "未找到可分期交易" in result["reply"]
    ckpt = get_workflow_thread_checkpoint(sid)
    assert ckpt is not None
    assert ckpt["current_agent"] == "transaction_finder"
    assert ckpt["agents_completed"] == ["transaction_finder"]
    clear_session(sid)
