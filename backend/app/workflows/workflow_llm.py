"""V3.3+ — 工作流多 Agent LLM 步骤（每步独立 System Prompt）"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from typing import Any, Dict, List

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

import app.config as config_mod
from app.tracing import get_langchain_callbacks

DISCLAIMER = "以上信息仅供参考，具体以账单为准。"

AGENT_PROMPTS: Dict[str, str] = {
    "bill_fetcher": (
        "你是 FinAgent 账单查询 Agent（bill_fetcher）。"
        "根据结构化 Tool 数据，用 1-2 句话说明已拉取的账单月份、总额、扫描交易笔数。"
        "禁止编造未出现在数据中的金额。"
    ),
    "anomaly_analyzer": (
        "你是 FinAgent 异常分析 Agent（anomaly_analyzer）。"
        "根据 flagged_transactions 列表分析可疑点（大额、境外、超均值）。"
        "若无 flagged 条目，明确说明未发现明显异常。不要编造交易。"
    ),
    "report_writer": (
        "你是 FinAgent 报告撰写 Agent（report_writer）。"
        "综合前序分析，输出面向客户的「异常消费分析报告」，条理清晰，中文。"
        f"末尾必须包含：{DISCLAIMER}"
    ),
    "transaction_finder": (
        "你是 FinAgent 交易检索 Agent（transaction_finder）。"
        "说明为用户找到哪笔可分期交易（日期、商户、金额）。未找到则如实说明。"
    ),
    "installment_calculator": (
        "你是 FinAgent 分期计算 Agent（installment_calculator）。"
        "根据 installment_plan 数据说明期数、每期还款、总手续费。数值必须与数据一致。"
    ),
    "recommendation_advisor": (
        "你是 FinAgent 分期推荐 Agent（recommendation_advisor）。"
        "给出分期方案建议与办理提示，专业简洁。"
        f"末尾必须包含：{DISCLAIMER}"
    ),
    "rules_lookup": (
        "你是 FinAgent 规则查询 Agent（rules_lookup）。"
        "根据 card_rules 数据向用户说明还款日调整规则要点。"
    ),
    "permission_checker": (
        "你是 FinAgent 权限校验 Agent（permission_checker）。"
        "根据 permission 字段说明目标还款日是否可申请及原因。"
    ),
    "ticket_creator": (
        "你是 FinAgent 工单 Agent（ticket_creator）。"
        "若 ticket 存在，告知工单号与 SLA；若未通过权限校验则无需创建工单。"
        f"末尾必须包含：{DISCLAIMER}"
    ),
}


@lru_cache(maxsize=1)
def _get_llm():
    return ChatOpenAI(
        model=config_mod.settings.openai_model,
        api_key=config_mod.settings.openai_api_key,
        base_url=config_mod.settings.openai_base_url,
        temperature=0.2,
    )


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
    """单个 Agent 节点调用 LLM（独立 System Prompt，兼容旧接口）。"""
    system = AGENT_PROMPTS.get(
        agent_id,
        f"你是 FinAgent 工作流 Agent（{agent_id}）。基于数据回答，禁止编造数值。",
    )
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
    llm = _get_llm()
    callbacks = get_langchain_callbacks(session_id, scene=f"workflow:{workflow_id}")
    prior_text = "\n".join(
        f"[{aid}] {text}" for aid, text in prior_outputs.items() if text
    )
    system = system_prompt or AGENT_PROMPTS.get(
        agent_id,
        f"你是 FinAgent 工作流 Agent（{agent_id}）。基于数据回答，禁止编造数值。",
    )
    human = (
        f"用户原始问题：{user_message}\n\n"
        f"工作流：{workflow_id}\n"
        f"当前 Agent：{agent_id}\n\n"
        f"结构化事实（Tool 结果，必须遵守）：\n"
        f"{json.dumps(facts, ensure_ascii=False, indent=2)}\n\n"
        f"前序 Agent 输出：\n{prior_text or '（无）'}"
    )
    response = llm.invoke(
        [SystemMessage(content=system), HumanMessage(content=human)],
        config={"callbacks": callbacks},
    )
    content = response.content if isinstance(response.content, str) else str(response.content)
    text = content.strip()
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
    """按 agents_used 顺序逐步调用 LLM（兼容旧接口）。"""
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
    _get_llm.cache_clear()
