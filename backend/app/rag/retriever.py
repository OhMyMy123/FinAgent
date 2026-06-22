"""V4.1.0/V4.1.1 — 柜员 RAG 检索门面（keyword | vector；hybrid → V4.1.2）"""

from __future__ import annotations

import logging
from typing import Any, Dict

import app.config as config_mod
from app.rag.chunker import clear_chunk_cache, load_chunks
from app.rag.embedder import clear_embedder_cache
from app.rag.keyword_retriever import search_chunks_keyword
from app.rag.models import search_result_payload
from app.rag.vector_retriever import search_chunks_vector
from app.rag.vector_store import clear_vector_index_cache, get_vector_index

logger = logging.getLogger(__name__)


def clear_rag_cache() -> None:
    clear_chunk_cache()
    clear_vector_index_cache()
    clear_embedder_cache()


def chunk_count() -> int:
    return len(load_chunks())


def vector_index_ready() -> bool:
    path = config_mod.settings.rag_embeddings_path.strip() or None
    return get_vector_index(config_mod.settings.rag_chunk_path.strip() or None, path) is not None


def search_knowledge(query: str, top_k: int = 3) -> Dict[str, Any]:
    backend = config_mod.settings.rag_backend
    chunk_path = config_mod.settings.rag_chunk_path.strip() or None
    emb_path = config_mod.settings.rag_embeddings_path.strip() or None
    chunks = list(load_chunks(chunk_path))

    if backend == "vector":
        try:
            documents = search_chunks_vector(
                query,
                top_k=top_k,
                chunks_path=chunk_path,
                embeddings_path=emb_path,
            )
            if documents:
                return search_result_payload(
                    query,
                    documents,
                    retrieval_method="vector",
                    rag_backend="vector",
                )
        except Exception as exc:
            logger.warning("向量检索失败，回退 keyword: %s", exc)

        documents = search_chunks_keyword(query, chunks, top_k=top_k)
        return search_result_payload(
            query,
            documents,
            retrieval_method="keyword_fallback",
            rag_backend="vector",
        )

    if backend == "hybrid":
        logger.info("RAG hybrid 尚未实现 (V4.1.2)，使用 keyword")
        documents = search_chunks_keyword(query, chunks, top_k=top_k)
        return search_result_payload(
            query,
            documents,
            retrieval_method="keyword",
            rag_backend="keyword",
        )

    documents = search_chunks_keyword(query, chunks, top_k=top_k)
    return search_result_payload(
        query,
        documents,
        retrieval_method="keyword",
        rag_backend="keyword",
    )
