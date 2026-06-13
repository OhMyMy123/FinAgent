"""V3.4 — 信用卡工作流（已迁移至 agent_nodes + graph_builder）"""

from __future__ import annotations

from typing import Any, Dict

from app.workflows.runner import run_workflow


def run_credit_card_workflow(
    workflow_id: str,
    message: str,
    session_id: str,
) -> Dict[str, Any]:
    """兼容旧调用方；实际由多节点 LangGraph 执行。"""
    return run_workflow(workflow_id, message, session_id)
