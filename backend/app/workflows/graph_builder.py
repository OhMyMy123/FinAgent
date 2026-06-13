"""V3.4 — 从 YAML 动态编译多 Agent LangGraph 工作流"""

from __future__ import annotations

from typing import Any, Dict, Literal

from langgraph.graph import END, StateGraph

from app.checkpoint import get_langgraph_checkpointer, get_workflow_thread_checkpoint, workflow_thread_config
from app.workflows.plugin_executor import make_agent_plugin_node
from app.workflows.registry import get_workflow
from app.workflows.state import WorkflowGraphState

_graph_cache: Dict[str, Any] = {}


def _route_continue(state: WorkflowGraphState) -> Literal["continue", "end"]:
    if state.get("early_exit"):
        return "end"
    return "continue"


def _compile_workflow_graph(workflow_id: str):
    wf = get_workflow(workflow_id)
    if wf is None:
        raise ValueError(f"未知工作流: {workflow_id}")

    agents = wf.agents
    if not agents:
        raise ValueError(f"工作流 {workflow_id} 未定义 agents")

    graph = StateGraph(WorkflowGraphState)
    for agent_id in agents:
        graph.add_node(agent_id, make_agent_plugin_node(workflow_id, agent_id))

    graph.set_entry_point(agents[0])

    for index, agent_id in enumerate(agents):
        if index == len(agents) - 1:
            graph.add_edge(agent_id, END)
        else:
            next_agent = agents[index + 1]
            graph.add_conditional_edges(
                agent_id,
                _route_continue,
                {"continue": next_agent, "end": END},
            )

    return graph.compile(checkpointer=get_langgraph_checkpointer())


def get_workflow_graph(workflow_id: str):
    if workflow_id not in _graph_cache:
        _graph_cache[workflow_id] = _compile_workflow_graph(workflow_id)
    return _graph_cache[workflow_id]


def reset_workflow_graphs() -> None:
    _graph_cache.clear()


def get_workflow_checkpoint(session_id: str) -> Dict[str, Any] | None:
    return get_workflow_thread_checkpoint(session_id)
