"""SSE 流式输出工具"""

import asyncio
from typing import AsyncIterator, Dict, List

from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage


def message_chunk_text(chunk: BaseMessage) -> str:
    if not isinstance(chunk, (AIMessage, AIMessageChunk)):
        return ""
    content = chunk.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: List[str] = []
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                parts.append(block.get("text", ""))
            elif isinstance(block, str):
                parts.append(block)
        return "".join(parts)
    return str(content) if content else ""


async def emit_text_tokens(
    text: str,
    *,
    chunk_size: int = 2,
    delay_seconds: float = 0.03,
) -> AsyncIterator[Dict[str, str]]:
    """将完整文本拆成小块逐段推送，配合 asyncio.sleep 触发 flush。"""
    if not text:
        return
    step = max(1, chunk_size)
    for i in range(0, len(text), step):
        yield {"type": "token", "content": text[i : i + step]}
        await asyncio.sleep(delay_seconds)


async def emit_guard_replace(old: str, new: str) -> AsyncIterator[Dict[str, str]]:
    """Guard 修正时清空并推送安全回复。"""
    if old == new:
        return
    yield {"type": "replace", "content": new}
