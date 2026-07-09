"""V4.1.5 — 柜员 RAG 重排序（heuristic / none）"""

from __future__ import annotations

import logging
from typing import List, Protocol

import app.config as config_mod
from app.rag.models import SearchDocument

logger = logging.getLogger(__name__)


class Reranker(Protocol):
    provider: str

    def rerank(self, query: str, documents: List[SearchDocument], top_k: int) -> List[SearchDocument]:
        ...


def heuristic_relevance_score(query: str, doc: SearchDocument) -> float:
    """基于 title/keywords/content 的规则精排分（CI 可用，零 API）。"""
    q = query.lower()
    score = 0.0

    title = doc.title or ""
    if title and title in query:
        score += 8.0
    if title and any(part in title for part in q.replace("？", "").replace("?", "").split() if len(part) >= 2):
        score += 3.0

    content = (doc.content or "").lower()
    category = (doc.category or "").lower()

    keyword_hints = {
        "预约": ["预约", "登记", "提前"],
        "挂失": ["挂失", "丢卡", "冻结", "盗刷"],
        "开户": ["开户", "证件", "身份证", "新户"],
        "购汇": ["购汇", "外汇", "美元", "额度"],
        "双录": ["双录", "录音录像", "理财", "销售"],
        "密码": ["密码", "重置", "忘记"],
    }
    for hint, terms in keyword_hints.items():
        if any(t in q for t in terms):
            if hint in content or hint in title:
                score += 2.0

    for part in q.replace("？", "").replace("?", "").split():
        if len(part) >= 2 and part in content:
            score += 1.5
        if len(part) >= 2 and part in category:
            score += 1.0

    if "5万" in q or "五万" in q or "50000" in q:
        if "5 万" in doc.content or "5万" in doc.content or "五万" in doc.content:
            score += 4.0

    score += min(doc.score, 10.0) * 0.15
    return score


class HeuristicReranker:
    provider = "heuristic"

    def rerank(self, query: str, documents: List[SearchDocument], top_k: int) -> List[SearchDocument]:
        if not documents:
            return []

        ranked = sorted(
            documents,
            key=lambda d: heuristic_relevance_score(query, d),
            reverse=True,
        )[:top_k]

        out: List[SearchDocument] = []
        for doc in ranked:
            rerank_score = round(heuristic_relevance_score(query, doc), 4)
            base_method = doc.retrieval_method or "recall"
            out.append(
                SearchDocument(
                    id=doc.id,
                    doc_id=doc.doc_id,
                    chunk_id=doc.chunk_id,
                    title=doc.title,
                    category=doc.category,
                    content=doc.content,
                    score=rerank_score,
                    recall_score=doc.score,
                    chunk_index=doc.chunk_index,
                    retrieval_method=f"{base_method}_rerank",
                )
            )
        return out


class NoOpReranker:
    provider = "none"

    def rerank(self, query: str, documents: List[SearchDocument], top_k: int) -> List[SearchDocument]:
        return documents[:top_k]


def get_reranker() -> Reranker:
    provider = config_mod.settings.rag_rerank_provider_resolved
    if provider == "heuristic":
        return HeuristicReranker()
    return NoOpReranker()


def rerank_enabled() -> bool:
    return bool(config_mod.settings.rag_rerank_enabled)


def recall_candidate_k(top_k: int) -> int:
    if rerank_enabled():
        return max(top_k, config_mod.settings.rag_rerank_candidate_k, top_k * 2)
    return top_k


def apply_rerank(
    query: str,
    documents: List[SearchDocument],
    *,
    top_k: int,
    base_method: str,
) -> tuple[List[SearchDocument], str, bool]:
    """对召回候选精排并截断为 top_k。返回 (documents, retrieval_method, rerank_applied)。"""
    if not documents:
        return [], base_method, False

    if not rerank_enabled():
        return documents[:top_k], base_method, False

    try:
        reranker = get_reranker()
        reranked = reranker.rerank(query, documents, top_k=top_k)
        method = f"{base_method}_rerank" if base_method else "rerank"
        return reranked, method, True
    except Exception as exc:
        logger.warning("Rerank 失败，回退召回顺序: %s", exc)
        return documents[:top_k], base_method, False
