"""V4.1.1/V4.1.2 — 柜员 RAG chunk 级向量检索"""

from __future__ import annotations

import logging
from typing import List, Optional

from app.rag.embedder import Embedder
from app.rag.models import SearchDocument
from app.rag.vector_index import (
    VectorIndex,
    ensure_active_vector_index,
    get_active_vector_index,
    preferred_embedder,
)

logger = logging.getLogger(__name__)


def _hits_to_documents(hits: List[tuple]) -> List[SearchDocument]:
    docs: List[SearchDocument] = []
    for chunk, score in hits:
        docs.append(
            SearchDocument(
                id=chunk.chunk_id,
                doc_id=chunk.doc_id,
                chunk_id=chunk.chunk_id,
                title=chunk.title,
                category=chunk.category,
                content=chunk.content,
                score=round(float(score), 4),
                chunk_index=chunk.chunk_index,
                retrieval_method="vector",
            )
        )
    return docs


def search_chunks_vector(
    query: str,
    top_k: int = 3,
    *,
    index: Optional[VectorIndex] = None,
    embedder: Optional[Embedder] = None,
    chunks_path: Optional[str] = None,
    embeddings_path: Optional[str] = None,
    chroma_path: Optional[str] = None,
    chroma_collection: Optional[str] = None,
) -> List[SearchDocument]:
    idx = index or get_active_vector_index(
        chunks_path,
        embeddings_path,
        chroma_path,
        chroma_collection,
    )
    if idx is None:
        idx = ensure_active_vector_index(
            chunks_path,
            embeddings_path,
            chroma_path,
            chroma_collection,
            embedder=embedder,
        )

    emb = embedder or preferred_embedder(idx)
    query_vec = emb.embed_query(query)
    hits = idx.search(query_vec, top_k=top_k)
    if not hits:
        return []
    return _hits_to_documents(hits)
