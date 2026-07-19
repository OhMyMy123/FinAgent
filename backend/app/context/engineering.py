"""V5.6 — Context Engineering（历史裁剪 + Tool 结果截断）。"""

from __future__ import annotations

from typing import List, Optional

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, ToolMessage

import app.config as config_mod


def truncate_text(text: str, max_chars: int) -> str:
    if max_chars <= 0 or len(text) <= max_chars:
        return text
    keep = max(0, max_chars - 14)
    return text[:keep] + "...[truncated]"


def _truncate_message(msg: BaseMessage, max_tool_chars: int) -> BaseMessage:
    if isinstance(msg, ToolMessage):
        content = msg.content if isinstance(msg.content, str) else str(msg.content)
        new_content = truncate_text(content, max_tool_chars)
        if new_content == content:
            return msg
        return ToolMessage(
            content=new_content,
            tool_call_id=getattr(msg, "tool_call_id", "") or "",
            name=getattr(msg, "name", None),
        )
    if isinstance(msg, HumanMessage):
        content = msg.content if isinstance(msg.content, str) else str(msg.content)
        soft = max(max_tool_chars * 4, 4000)
        new_content = truncate_text(content, soft)
        if new_content == content:
            return msg
        return HumanMessage(content=new_content)
    return msg


def prepare_llm_messages(
    messages: List[BaseMessage],
    *,
    max_turns: Optional[int] = None,
    max_tool_chars: Optional[int] = None,
) -> List[BaseMessage]:
    """裁剪多轮对话并截断 Tool 内容，供 Agent invoke/astream 使用。

    - 保留全部 SystemMessage
    - 按「Human 开口的一轮」保留最近 max_turns 轮（含其间的 AI/Tool）
    - ToolMessage / 过长 Human/AI 按字符截断
    """
    if not config_mod.settings.context_engineering_enabled:
        return list(messages)

    turns = max_turns if max_turns is not None else int(config_mod.settings.context_max_turns)
    tool_chars = (
        max_tool_chars
        if max_tool_chars is not None
        else int(config_mod.settings.context_max_tool_chars)
    )
    turns = max(1, turns)
    tool_chars = max(32, tool_chars)

    systems = [m for m in messages if isinstance(m, SystemMessage)]
    rest = [m for m in messages if not isinstance(m, SystemMessage)]

    buckets: List[List[BaseMessage]] = []
    current: List[BaseMessage] = []
    for msg in reversed(rest):
        current.append(msg)
        if isinstance(msg, HumanMessage):
            buckets.append(list(reversed(current)))
            current = []
    if current:
        buckets.append(list(reversed(current)))
    buckets.reverse()
    kept = buckets[-turns:] if buckets else []
    flattened: List[BaseMessage] = []
    for bucket in kept:
        flattened.extend(bucket)

    return systems + [_truncate_message(m, tool_chars) for m in flattened]
