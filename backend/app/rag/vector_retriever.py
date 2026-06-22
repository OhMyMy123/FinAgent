"""V4.1.1 — 柜员 RAG chunk 级向量检索"""

from __future__ import annotations

import logging
from typing import List, Optional

from app.rag.embedder import Embedder, get_embedder
from app.rag.models import KnowledgeChunk, SearchDocument
from app.rag.vector_store import ChunkVectorIndex, ensure_vector_index, get_vector_index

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
    index: Optional[ChunkVectorIndex] = None,
    embedder: Optional[Embedder] = None,
    chunks_path: Optional[str] = None,
    embeddings_path: Optional[str] = None,
) -> List[SearchDocument]:
    idx = index or get_vector_index(chunks_path, embeddings_path)
    if idx is None:
        idx = ensure_vector_index(chunks_path, embeddings_path, embedder=embedder)

    emb = embedder or get_embedder(prefer_openai=idx.provider == "openai")
    query_vec = emb.embed_query(query)
    hits = idx.search(query_vec, top_k=top_k)
    if not hits:
        return []
    return _hits_to_documents(hits)
