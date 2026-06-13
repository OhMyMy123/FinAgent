"""V3.6 — LLM 工作流意图分类路由（LLM 模式）"""

from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from typing import List, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

import app.config as config_mod
from app.tracing import get_langchain_callbacks
from app.workflows.registry import WorkflowDefinition, load_workflows, resolve_workflow_by_keywords

logger = logging.getLogger(__name__)

ROUTER_SYSTEM = """你是 FinAgent 工作流路由分类器。
根据用户消息，从候选工作流中选择最合适的一条；若无匹配则返回 null。

规则：
1. 只输出一行 JSON，不要 markdown 或其它文字。
2. 格式：{"workflow_id": "<候选 id 或 null>", "reason": "<简短中文理由>"}
3. workflow_id 必须是候选列表中的 id，或 null。
4. 简单查账、余额、问候、与候选无关的问题 → null。
5. 语义接近某条工作流描述时，即使未出现固定关键词也应选中该工作流。
"""


@lru_cache(maxsize=1)
def _get_router_llm():
    return ChatOpenAI(
        model=config_mod.settings.openai_model,
        api_key=config_mod.settings.openai_api_key,
        base_url=config_mod.settings.openai_base_url,
        temperature=0.0,
    )


def clear_workflow_router_llm_cache() -> None:
    _get_router_llm.cache_clear()


def _workflows_for_scene(scene_id: str) -> List[WorkflowDefinition]:
    return [wf for wf in load_workflows().values() if wf.scene == scene_id]


def _build_catalog(workflows: List[WorkflowDefinition]) -> str:
    if not workflows:
        return "（无候选工作流）"
    lines = []
    for wf in workflows:
        lines.append(
            f"- id: {wf.id}\n  name: {wf.name}\n  description: {wf.description}"
        )
    return "\n".join(lines)


def _extract_json_object(text: str) -> Optional[dict]:
    text = (text or "").strip()
    if not text:
        return None
    try:
        data = json.loads(text)
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        pass
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        try:
            return json.loads(fence.group(1))
        except json.JSONDecodeError:
            pass
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None
    return None


def classify_workflow_llm(
    message: str,
    scene_id: str,
    session_id: Optional[str] = None,
) -> Optional[str]:
    """LLM 意图分类；成功解析时返回 workflow_id 或 None（明确不走工作流）。"""
    workflows = _workflows_for_scene(scene_id)
    if not workflows:
        return None

    valid_ids = {wf.id for wf in workflows}
    catalog = _build_catalog(workflows)
    llm = _get_router_llm()
    callbacks = get_langchain_callbacks(
        session_id or "workflow-router",
        scene=f"workflow_router:{scene_id}",
    )
    human = (
        f"场景: {scene_id}\n\n"
        f"候选工作流:\n{catalog}\n\n"
        f"用户消息：{message.strip()}\n\n"
        "请输出 JSON。"
    )
    response = llm.invoke(
        [SystemMessage(content=ROUTER_SYSTEM), HumanMessage(content=human)],
        config={"callbacks": callbacks},
    )
    content = response.content if isinstance(response.content, str) else str(response.content)
    data = _extract_json_object(content)
    if data is None:
        raise ValueError(f"无法解析路由 JSON: {content[:200]}")

    raw_id = data.get("workflow_id")
    if raw_id is None or raw_id == "null" or raw_id == "":
        return None
    wf_id = str(raw_id).strip()
    if wf_id not in valid_ids:
        raise ValueError(f"无效 workflow_id: {wf_id}")
    return wf_id


def resolve_workflow(
    message: str,
    scene_id: str,
    session_id: Optional[str] = None,
) -> Optional[str]:
    """Mock 模式：关键词；LLM 模式：模型分类，失败时回退关键词。"""
    if config_mod.settings.use_mock_agent:
        return resolve_workflow_by_keywords(message, scene_id)

    try:
        return classify_workflow_llm(message, scene_id, session_id)
    except Exception as exc:
        logger.warning("LLM 工作流路由失败，回退关键词: %s", exc)
        return resolve_workflow_by_keywords(message, scene_id)
