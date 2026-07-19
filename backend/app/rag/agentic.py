"""V5.6 — 轻量 Agentic / Corrective RAG（低分 rewrite 再查一次）。"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

import app.config as config_mod
from app.rag.retriever import search_knowledge

logger = logging.getLogger(__name__)

_FILLERS = (
    "请问",
    "一下",
    "帮我",
    "麻烦",
    "相关",
    "规定",
    "是什么",
    "怎么理解",
    "简要",
    "说下",
    "说说",
    "介绍",
    "一下",
    "？",
    "?",
    "。",
)

_SYNONYM_EXPAND: Dict[str, str] = {
    "反洗钱": "反洗钱 AML 洗钱 客户身份识别 大额交易",
    "洗钱": "反洗钱 AML 可疑交易",
    "利率": "利率 年化 息费 定价",
    "分期": "分期 手续费 期数",
    "理财": "理财 风险等级 产品说明书 收益率",
    "投诉": "投诉 纠纷 处理时效",
    "开户": "开户 身份核验 尽职调查",
}


def _top_score(payload: Dict[str, Any]) -> float:
    docs = payload.get("documents") or []
    if not docs:
        return 0.0
    try:
        return float(docs[0].get("score") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _needs_rewrite(payload: Dict[str, Any]) -> bool:
    docs = payload.get("documents") or []
    if not docs:
        return True
    threshold = float(config_mod.settings.agentic_rag_min_score)
    return _top_score(payload) < threshold


def heuristic_rewrite_query(query: str) -> str:
    """无 LLM 时的确定性改写：去口语填充 + 同义扩展。"""
    text = (query or "").strip()
    if not text:
        return text
    cleaned = text
    for filler in _FILLERS:
        cleaned = cleaned.replace(filler, " ")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    expansions: List[str] = []
    for key, extra in _SYNONYM_EXPAND.items():
        if key in text or key in cleaned:
            expansions.append(extra)
    if expansions:
        base = cleaned or text
        return f"{base} {' '.join(expansions)}"
    return cleaned or text


def llm_rewrite_query(query: str) -> Optional[str]:
    """可选 LLM 改写；失败返回 None。"""
    if config_mod.settings.use_mock_agent or not config_mod.settings.openai_api_key.strip():
        return None
    try:
        from app.model_gateway import get_chat_model
        from langchain_core.messages import HumanMessage

        llm = get_chat_model("chat")
        prompt = (
            "你是检索查询改写助手。把用户问题改写成更利于金融知识库检索的短查询，"
            "保留关键实体与术语，不要回答问题。只输出改写后的查询文本。\n"
            f"用户问题：{query}"
        )
        resp = llm.invoke([HumanMessage(content=prompt)])
        content = getattr(resp, "content", "") or ""
        if isinstance(content, list):
            content = "".join(str(x) for x in content)
        rewritten = str(content).strip().splitlines()[0].strip()
        if rewritten and rewritten != query:
            return rewritten
    except Exception as exc:  # noqa: BLE001
        logger.debug("agentic llm rewrite failed: %s", exc)
    return None


def rewrite_query(query: str) -> str:
    llm_q = llm_rewrite_query(query)
    if llm_q:
        return llm_q
    return heuristic_rewrite_query(query)


def search_with_agentic(query: str, top_k: int = 3) -> Dict[str, Any]:
    """先检索；若过差则 rewrite 再查一次，取更好结果。"""
    first = search_knowledge(query, top_k=top_k)
    first = dict(first)
    first.setdefault("original_query", query)
    first.setdefault("agentic_rewritten", False)
    first.setdefault("rewrite_count", 0)
    first.setdefault("rewritten_query", None)

    if not config_mod.settings.agentic_rag_enabled:
        return first
    max_rewrites = max(0, int(config_mod.settings.agentic_rag_max_rewrites))
    if max_rewrites <= 0 or not _needs_rewrite(first):
        return first

    rewritten = rewrite_query(query)
    if not rewritten or rewritten.strip() == query.strip():
        return first

    second = search_knowledge(rewritten, top_k=top_k)
    second = dict(second)
    use_second = _top_score(second) > _top_score(first) or (
        not (first.get("documents")) and bool(second.get("documents"))
    )
    chosen = second if use_second else first
    chosen = dict(chosen)
    chosen["original_query"] = query
    chosen["rewritten_query"] = rewritten
    chosen["agentic_rewritten"] = True
    chosen["rewrite_count"] = 1
    chosen["agentic_used_rewrite_result"] = use_second
    if use_second:
        # 对外 query 仍可保留改写后的，便于调试；同时保留 original
        chosen["query"] = rewritten
    return chosen
