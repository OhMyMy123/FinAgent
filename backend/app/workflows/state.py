"""V3.4 — 多 Agent 工作流 LangGraph 共享状态"""

from __future__ import annotations

from typing import Any, Dict, List, TypedDict


class WorkflowGraphState(TypedDict, total=False):
    message: str
    session_id: str
    workflow_id: str
    workflow_name: str
    agents_used: List[str]
    current_agent: str
    facts: Dict[str, Any]
    step_outputs: Dict[str, str]
    agents_completed: List[str]
    tool_calls: list
    reply: str
    early_exit: bool
    guard_passed: bool
    guard_notes: str
    handoff: bool
    mode: str
    citations: list
    awaiting_confirmation: bool
    pending_action: dict
