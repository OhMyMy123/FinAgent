"""V4.1.2 — 柜员 RAG Hybrid 检索（keyword + vector，RRF 融合）"""

from __future__ import annotations

import logging
from typing import List, Optional

import app.config as config_mod
from app.rag.keyword_retriever import search_chunks_keyword
from app.rag.models import KnowledgeChunk, SearchDocument
from app.rag.vector_retriever import search_chunks_vector

logger = logging.getLogger(__name__)


def rrf_fuse(
    keyword_docs: List[SearchDocument],
    vector_docs: List[SearchDocument],
    *,
    top_k: int = 3,
    rrf_k: Optional[int] = None,
) -> List[SearchDocument]:
    """Reciprocal Rank Fusion：合并 keyword 与 vector 两路排序。"""
    k = rrf_k if rrf_k is not None else config_mod.settings.rag_hybrid_rrf_k
    fused_scores: dict[str, float] = {}
    chunk_by_id: dict[str, SearchDocument] = {}

    for rank, doc in enumerate(keyword_docs):
        fused_scores[doc.chunk_id] = fused_scores.get(doc.chunk_id, 0.0) + 1.0 / (k + rank + 1)
        chunk_by_id.setdefault(doc.chunk_id, doc)

    for rank, doc in enumerate(vector_docs):
        fused_scores[doc.chunk_id] = fused_scores.get(doc.chunk_id, 0.0) + 1.0 / (k + rank + 1)
        chunk_by_id[doc.chunk_id] = doc

    ordered = sorted(fused_scores.items(), key=lambda item: item[1], reverse=True)[:top_k]
    results: List[SearchDocument] = []
    for chunk_id, score in ordered:
        base = chunk_by_id[chunk_id]
        results.append(
            SearchDocument(
                id=base.id,
                doc_id=base.doc_id,
                chunk_id=base.chunk_id,
                title=base.title,
                category=base.category,
                content=base.content,
                score=round(score, 4),
                chunk_index=base.chunk_index,
                retrieval_method="hybrid",
            )
        )
    return results


def search_chunks_hybrid(
    query: str,
    chunks: List[KnowledgeChunk],
    top_k: int = 3,
    *,
    chunks_path: Optional[str] = None,
    embeddings_path: Optional[str] = None,
    chroma_path: Optional[str] = None,
    chroma_collection: Optional[str] = None,
) -> tuple[List[SearchDocument], str]:
    """
    Hybrid 检索。返回 (documents, retrieval_method)。
    retrieval_method: hybrid | hybrid_keyword_fallback | hybrid_vector_fallback
    """
    fetch_k = max(top_k * 2, top_k)
    keyword_docs = search_chunks_keyword(query, chunks, top_k=fetch_k)

    vector_docs: List[SearchDocument] = []
    vector_error: Optional[Exception] = None
    try:
        vector_docs = search_chunks_vector(
            query,
            top_k=fetch_k,
            chunks_path=chunks_path,
            embeddings_path=embeddings_path,
            chroma_path=chroma_path,
            chroma_collection=chroma_collection,
        )
    except Exception as exc:
        vector_error = exc
        logger.warning("Hybrid 向量路失败: %s", exc)

    if vector_error and keyword_docs:
        tagged = [
            SearchDocument(
                id=d.id,
                doc_id=d.doc_id,
                chunk_id=d.chunk_id,
                title=d.title,
                category=d.category,
                content=d.content,
                score=d.score,
                chunk_index=d.chunk_index,
                retrieval_method="keyword",
            )
            for d in keyword_docs[:top_k]
        ]
        return tagged, "hybrid_keyword_fallback"

    if not vector_docs and keyword_docs:
        tagged = [
            SearchDocument(
                id=d.id,
                doc_id=d.doc_id,
                chunk_id=d.chunk_id,
                title=d.title,
                category=d.category,
                content=d.content,
                score=d.score,
                chunk_index=d.chunk_index,
                retrieval_method="keyword",
            )
            for d in keyword_docs[:top_k]
        ]
        return tagged, "hybrid_keyword_fallback"

    if vector_docs and not keyword_docs:
        tagged = [
            SearchDocument(
                id=d.id,
                doc_id=d.doc_id,
                chunk_id=d.chunk_id,
                title=d.title,
                category=d.category,
                content=d.content,
                score=d.score,
                chunk_index=d.chunk_index,
                retrieval_method="vector",
            )
            for d in vector_docs[:top_k]
        ]
        return tagged, "hybrid_vector_fallback"

    if not vector_docs and not keyword_docs:
        return [], "hybrid"

    min_score = config_mod.settings.rag_vector_min_score
    if vector_docs and vector_docs[0].score < min_score and keyword_docs:
        logger.info(
            "Hybrid：向量 Top1 分数 %.4f < 阈值 %.4f，以 keyword 为主融合",
            vector_docs[0].score,
            min_score,
        )

    fused = rrf_fuse(keyword_docs, vector_docs, top_k=top_k)
    return fused, "hybrid"
