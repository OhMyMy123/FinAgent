"""V3.5 — 工作流 YAML 插件 Agent 节点通用执行器"""

from __future__ import annotations

import json
from typing import Any, Dict, List

import app.config as config_mod
from app.hitl.gate import is_hitl_pending
from app.schemas import ToolCallRecord
from app.tools.registry import invoke_tool
from app.workflows.context import (
    DEFAULT_DISCLAIMER,
    build_template_context,
    coerce_arg_value,
    eval_when,
    resolve_template,
)
from app.workflows.processors import run_processors
from app.workflows.registry import WorkflowAgentPlugin, get_workflow, get_workflow_agent
from app.workflows.state import WorkflowGraphState
from app.workflows.workflow_llm import run_llm_agent_step_with_prompt


def _tool_record(name: str, args: Dict[str, Any], data: Dict[str, Any]) -> ToolCallRecord:
    if is_hitl_pending(data):
        return ToolCallRecord(
            name=name,
            args=args,
            result_summary="待用户确认",
            pending=True,
        )
    if data.get("code") == "tool_forbidden":
        summary = str(data.get("error") or "Tool 无权限")
        return ToolCallRecord(name=name, args=args, result_summary=summary, denied=True)
    summary = data.get("message") or data.get("error") or json.dumps(data, ensure_ascii=False)[:120]
    if name == "get_bill_summary" and "total_amount" in data:
        summary = f"{data.get('month')} 账单 {data['total_amount']} 元"
    elif name == "list_transactions":
        summary = f"共 {data.get('count', 0)} 笔交易"
    elif name == "calculate_installment" and "monthly_payment" in data:
        summary = f"{data['periods']}期 每期 {data['monthly_payment']} 元"
    elif name == "query_card_rules" and "title" in data:
        summary = str(data.get("title", ""))
    elif name == "create_service_ticket" and "ticket_id" in data:
        summary = f"工单 {data['ticket_id']}"
    return ToolCallRecord(name=name, args=args, result_summary=summary)


def _append_tools(state: WorkflowGraphState, *records: ToolCallRecord) -> List[Any]:
    existing: List[Any] = list(state.get("tool_calls") or [])
    for rec in records:
        existing.append(rec.model_dump())
    return existing


def _merge_step_output(state: WorkflowGraphState, agent_id: str, text: str) -> Dict[str, str]:
    outputs = dict(state.get("step_outputs") or {})
    if text:
        outputs[agent_id] = text
    return outputs


def _base_patch(state: WorkflowGraphState, agent_id: str, **extra: Any) -> Dict[str, Any]:
    completed = list(state.get("agents_completed") or [])
    completed.append(agent_id)
    patch: Dict[str, Any] = {"current_agent": agent_id, "agents_completed": completed}
    patch.update(extra)
    return patch


def _resolve_args(raw_args: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
    resolved: Dict[str, Any] = {}
    for key, value in raw_args.items():
        if isinstance(value, str):
            resolved[key] = coerce_arg_value(resolve_template(value, ctx))
        elif isinstance(value, dict):
            nested = {
                k: coerce_arg_value(resolve_template(v, ctx)) if isinstance(v, str) else v
                for k, v in value.items()
            }
            resolved[key] = nested
        else:
            resolved[key] = value
    return resolved


def _pick_mock_template(agent: WorkflowAgentPlugin, ctx: Dict[str, Any]) -> str:
    for item in agent.mock_templates:
        if item.is_default:
            continue
        if item.when and eval_when(item.when, ctx):
            return resolve_template(item.template, ctx)
    for item in agent.mock_templates:
        if item.is_default:
            return resolve_template(item.template, ctx)
    return ""


def execute_agent_plugin(
    state: WorkflowGraphState,
    workflow_id: str,
    agent_id: str,
) -> WorkflowGraphState:
    wf = get_workflow(workflow_id)
    if wf is None:
        raise ValueError(f"未知工作流: {workflow_id}")

    agent = get_workflow_agent(workflow_id, agent_id)
    message = state["message"]
    session_id = state["session_id"]
    facts = dict(state.get("facts") or {})
    vars: Dict[str, Any] = {"session_id": session_id}
    disclaimer = wf.disclaimer or DEFAULT_DISCLAIMER

    exec_ctx: Dict[str, Any] = {
        "message": message,
        "session_id": session_id,
        "facts": facts,
        "vars": vars,
        "disclaimer": disclaimer,
    }

    exec_ctx = run_processors(agent.preprocess, exec_ctx)
    facts = exec_ctx["facts"]
    template_ctx = build_template_context(message, session_id, facts, exec_ctx["vars"], disclaimer)
    tool_calls = _append_tools(state)

    for step in agent.tools:
        if step.when and not eval_when(step.when, template_ctx):
            continue
        args = _resolve_args(step.args, template_ctx)
        data = invoke_tool(step.tool, args)
        tool_calls = _append_tools({"tool_calls": tool_calls}, _tool_record(step.tool, args, data))
        if is_hitl_pending(data):
            pending = data.get("pending_action") or {}
            reply = str(data.get("message") or "该操作需您确认后才会执行。")
            return _base_patch(
                state,
                agent_id,
                tool_calls=tool_calls,
                facts=facts,
                reply=reply,
                awaiting_confirmation=True,
                pending_action=pending,
                mode=state.get("mode") or ("mock" if config_mod.settings.use_mock_agent else "llm"),
            )
        if step.save_as:
            facts[step.save_as] = data
            template_ctx[step.save_as] = data

    exec_ctx["facts"] = facts
    exec_ctx = run_processors(agent.postprocess, exec_ctx)
    facts = exec_ctx["facts"]
    template_ctx = build_template_context(message, session_id, facts, exec_ctx["vars"], disclaimer)

    if agent.early_exit and agent.early_exit.when and eval_when(agent.early_exit.when, template_ctx):
        reply = resolve_template(agent.early_exit.template, template_ctx)
        return _base_patch(
            state,
            agent_id,
            tool_calls=tool_calls,
            facts=facts,
            reply=reply,
            early_exit=True,
            mode=agent.early_exit.mode,
        )

    is_final = agent.is_final
    if is_final:
        if config_mod.settings.use_mock_agent:
            reply = _pick_mock_template(agent, template_ctx)
            mode = "mock"
        else:
            reply = run_llm_agent_step_with_prompt(
                workflow_id,
                message,
                session_id,
                agent_id,
                agent.system_prompt,
                facts,
                state.get("step_outputs") or {},
                is_final=True,
                disclaimer=disclaimer,
            )
            mode = "llm"
        return _base_patch(
            state,
            agent_id,
            tool_calls=tool_calls,
            facts=facts,
            reply=reply,
            mode=mode,
            step_outputs=_merge_step_output(state, agent_id, reply),
        )

    step_text = ""
    if not config_mod.settings.use_mock_agent:
        step_text = run_llm_agent_step_with_prompt(
            workflow_id,
            message,
            session_id,
            agent_id,
            agent.system_prompt,
            facts,
            state.get("step_outputs") or {},
            is_final=False,
            disclaimer=disclaimer,
        )

    return _base_patch(
        state,
        agent_id,
        tool_calls=tool_calls,
        facts=facts,
        step_outputs=_merge_step_output(state, agent_id, step_text),
    )


def make_agent_plugin_node(workflow_id: str, agent_id: str):
    def _node(state: WorkflowGraphState) -> WorkflowGraphState:
        return execute_agent_plugin(state, workflow_id, agent_id)

    return _node
