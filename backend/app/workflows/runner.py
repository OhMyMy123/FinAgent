"""V3.4 — LangGraph 多 Agent 工作流编排（每 Agent 一个 node）"""

from __future__ import annotations

from typing import Any, AsyncIterator, Dict, List, Optional

import app.config as config_mod
from app.checkpoint import workflow_thread_config
from app.session_store import append_turn_history
from app.workflows.graph_builder import get_workflow_graph, reset_workflow_graphs
from app.workflows.registry import get_workflow
from app.workflows.state import WorkflowGraphState


def _initial_state(workflow_id: str, message: str, session_id: str) -> WorkflowGraphState:
    wf = get_workflow(workflow_id)
    if wf is None:
        raise ValueError(f"未知工作流: {workflow_id}")
    return {
        "message": message,
        "session_id": session_id,
        "workflow_id": workflow_id,
        "workflow_name": wf.name,
        "agents_used": list(wf.agents),
        "facts": {},
        "step_outputs": {},
        "agents_completed": [],
        "tool_calls": [],
        "mode": "mock" if config_mod.settings.use_mock_agent else "llm",
        "guard_passed": True,
        "handoff": False,
        "citations": [],
    }


def _guard_notes(mode: str) -> str:
    if mode == "mock":
        return "V3.5 工作流 YAML 插件（Mock 模板）"
    return "V3.5 工作流 YAML 插件（LLM 逐步骤），数值来自 Tool"


def _state_to_result(state: WorkflowGraphState) -> Dict[str, Any]:
    workflow_id = state.get("workflow_id", "")
    wf = get_workflow(workflow_id)
    mode = state.get("mode") or ("mock" if config_mod.settings.use_mock_agent else "llm")
    return {
        "reply": state.get("reply", ""),
        "tool_calls": state.get("tool_calls") or [],
        "guard_passed": state.get("guard_passed", True),
        "guard_notes": _guard_notes(mode),
        "handoff": state.get("handoff", False),
        "mode": mode,
        "citations": state.get("citations") or [],
        "workflow_id": workflow_id,
        "workflow_name": state.get("workflow_name") or (wf.name if wf else ""),
        "agents_used": state.get("agents_used") or (wf.agents if wf else []),
        "current_agent": state.get("current_agent"),
        "step_outputs": state.get("step_outputs") or {},
        "awaiting_confirmation": state.get("awaiting_confirmation", False),
        "pending_action": state.get("pending_action"),
    }


def _extract_new_tools(before: List[Any], after: List[Any]) -> List[Any]:
    if len(after) <= len(before):
        return []
    return after[len(before) :]


def reset_workflow_graph() -> None:
    reset_workflow_graphs()


def run_workflow(
    workflow_id: str,
    message: str,
    session_id: str,
) -> Dict[str, Any]:
    wf = get_workflow(workflow_id)
    if wf is None:
        raise ValueError(f"未知工作流: {workflow_id}")

    graph = get_workflow_graph(workflow_id)
    config = workflow_thread_config(session_id)
    state = graph.invoke(_initial_state(workflow_id, message, session_id), config=config)
    result = _state_to_result(state)
    append_turn_history(session_id, message, result["reply"])
    return result


def _tool_event(tc: Any) -> Dict[str, Any]:
    if isinstance(tc, dict):
        return {
            "type": "tool",
            "name": tc.get("name", ""),
            "args": tc.get("args", {}),
            "result_summary": tc.get("result_summary", ""),
        }
    return {
        "type": "tool",
        "name": tc.name,
        "args": tc.args,
        "result_summary": tc.result_summary,
    }


async def astream_workflow_turn(
    workflow_id: str,
    message: str,
    session_id: str,
) -> AsyncIterator[Dict[str, Any]]:
    from app.streaming import emit_text_tokens

    graph = get_workflow_graph(workflow_id)
    config = workflow_thread_config(session_id)
    initial = _initial_state(workflow_id, message, session_id)
    tools_seen: List[Any] = list(initial.get("tool_calls") or [])
    agents_completed: List[str] = []

    for chunk in graph.stream(initial, config=config, stream_mode="updates"):
        for node_name, node_update in chunk.items():
            agents_completed.append(node_name)
            new_tools = _extract_new_tools(tools_seen, node_update.get("tool_calls") or tools_seen)
            tools_seen = list(node_update.get("tool_calls") or tools_seen)
            for tc in new_tools:
                yield _tool_event(tc)

            yield {
                "type": "agent",
                "agent": node_name,
                "agents": list(agents_completed),
                "workflow_id": workflow_id,
                "workflow_name": initial.get("workflow_name", ""),
            }

    final_snapshot = graph.get_state(config)
    state = final_snapshot.values if final_snapshot else {}
    result = _state_to_result(state)
    append_turn_history(session_id, message, result["reply"])

    reply = result.get("reply", "")
    async for token in emit_text_tokens(reply, chunk_size=2, delay_seconds=0.03):
        yield token

    yield {
        "type": "done",
        "session_id": session_id,
        "scene": "credit_card",
        "mode": result.get("mode", "mock"),
        "guard_passed": result.get("guard_passed", True),
        "guard_notes": result.get("guard_notes", ""),
        "handoff": result.get("handoff", False),
        "awaiting_confirmation": result.get("awaiting_confirmation", False),
        "pending_action": result.get("pending_action"),
        "citations": result.get("citations", []),
        "tool_calls": result.get("tool_calls", []),
        "reply": reply,
        "workflow_id": workflow_id,
        "workflow_name": result.get("workflow_name", ""),
        "agents_used": result.get("agents_used", []),
        "current_agent": result.get("current_agent"),
    }


def workflow_count() -> int:
    from app.workflows.registry import load_workflows

    return len(load_workflows())
