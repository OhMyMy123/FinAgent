"""V3.3+ — workflow multi-agent LLM steps (V5.1 prompts + V5.2 gateway)."""

from __future__ import annotations

import json
from typing import Any, Dict, List

from langchain_core.messages import HumanMessage, SystemMessage

from app.model_gateway import invoke_with_failover
from app.prompts import PromptNotFoundError, get_workflow_agent_prompt, load_prompt
from app.tracing import build_run_config

_DISCLAIMER_FALLBACK = "以上信息仅供参考，具体以账单为准。"


def _workflow_disclaimer() -> str:
    try:
        rec = load_prompt("workflow_agents.report_writer")
        return str(
            (rec.meta.get("defaults") or {}).get("disclaimer") or _DISCLAIMER_FALLBACK
        )
    except PromptNotFoundError:
        return _DISCLAIMER_FALLBACK


DISCLAIMER = _workflow_disclaimer()


def _ensure_disclaimer(text: str, disclaimer: str = DISCLAIMER) -> str:
    if disclaimer in text:
        return text
    return f"{text.rstrip()}\n\n{disclaimer}"


def run_llm_agent_step(
    workflow_id: str,
    user_message: str,
    session_id: str,
    agent_id: str,
    facts: Dict[str, Any],
    prior_outputs: Dict[str, str],
    *,
    is_final: bool = False,
) -> str:
    """Single agent node via Model Gateway (chat -> fallback)."""
    system = get_workflow_agent_prompt(agent_id, disclaimer=DISCLAIMER)
    return run_llm_agent_step_with_prompt(
        workflow_id,
        user_message,
        session_id,
        agent_id,
        system,
        facts,
        prior_outputs,
        is_final=is_final,
        disclaimer=DISCLAIMER,
    )


def run_llm_agent_step_with_prompt(
    workflow_id: str,
    user_message: str,
    session_id: str,
    agent_id: str,
    system_prompt: str,
    facts: Dict[str, Any],
    prior_outputs: Dict[str, str],
    *,
    is_final: bool = False,
    disclaimer: str = DISCLAIMER,
) -> str:
    config = build_run_config(session_id, scene=f"workflow:{workflow_id}")
    prior_text = "\n".join(
        f"[{aid}] {text}" for aid, text in prior_outputs.items() if text
    )
    system = system_prompt or get_workflow_agent_prompt(agent_id, disclaimer=disclaimer)
    human = (
        f"用户原始问题：{user_message}\n\n"
        f"工作流：{workflow_id}\n"
        f"当前 Agent：{agent_id}\n\n"
        f"结构化事实（Tool 结果，必须遵守）：\n"
        f"{json.dumps(facts, ensure_ascii=False, indent=2)}\n\n"
        f"前序 Agent 输出：\n{prior_text or '（无）'}"
    )
    result = invoke_with_failover(
        [SystemMessage(content=system), HumanMessage(content=human)],
        role="chat",
        config=config,
    )
    text = result.content
    if is_final:
        return _ensure_disclaimer(text, disclaimer)
    return text


def run_llm_workflow_steps(
    workflow_id: str,
    user_message: str,
    session_id: str,
    agents_used: List[str],
    facts: Dict[str, Any],
) -> str:
    prior: Dict[str, str] = {}
    accumulated = ""
    for i, agent_id in enumerate(agents_used):
        is_final = i == len(agents_used) - 1
        accumulated = run_llm_agent_step(
            workflow_id,
            user_message,
            session_id,
            agent_id,
            facts,
            prior,
            is_final=is_final,
        )
        prior[agent_id] = accumulated
    return accumulated


def clear_workflow_llm_cache() -> None:
    from app.model_gateway import clear_gateway_cache

    clear_gateway_cache()
