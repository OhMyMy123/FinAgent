"""V4.1.2 — 向量索引门面（JSON 内存 | Chroma 持久化）"""

from __future__ import annotations

from typing import Optional, Protocol, Union, runtime_checkable

import app.config as config_mod
from app.rag.chroma_store import (
    ChromaVectorIndex,
    clear_chroma_index_cache,
    ensure_chroma_index,
    get_chroma_index,
)
from app.rag.embedder import Embedder, get_embedder
from app.rag.vector_store import (
    ChunkVectorIndex,
    clear_vector_index_cache,
    ensure_vector_index,
    get_vector_index,
)

VectorIndex = Union[ChunkVectorIndex, ChromaVectorIndex]


@runtime_checkable
class VectorIndexProtocol(Protocol):
    provider: str
    model: str

    def search(self, query_vector: list[float], top_k: int = 3): ...


def _resolved_vector_store() -> str:
    store = config_mod.settings.rag_vector_store.strip().lower() or "json"
    return store if store in ("json", "chroma") else "json"


def get_active_vector_index(
    chunks_path: Optional[str] = None,
    embeddings_path: Optional[str] = None,
    chroma_path: Optional[str] = None,
    chroma_collection: Optional[str] = None,
) -> Optional[VectorIndex]:
    if _resolved_vector_store() == "chroma":
        cp = chroma_path or config_mod.settings.rag_chroma_path.strip() or None
        cc = chroma_collection or config_mod.settings.rag_chroma_collection.strip() or None
        return get_chroma_index(cp, cc, chunks_path)
    ep = embeddings_path or config_mod.settings.rag_embeddings_path.strip() or None
    return get_vector_index(chunks_path, ep)


def ensure_active_vector_index(
    chunks_path: Optional[str] = None,
    embeddings_path: Optional[str] = None,
    chroma_path: Optional[str] = None,
    chroma_collection: Optional[str] = None,
    *,
    embedder: Optional[Embedder] = None,
) -> VectorIndex:
    if _resolved_vector_store() == "chroma":
        cp = chroma_path or config_mod.settings.rag_chroma_path.strip() or None
        cc = chroma_collection or config_mod.settings.rag_chroma_collection.strip() or None
        return ensure_chroma_index(cp, cc, chunks_path, embedder=embedder)
    ep = embeddings_path or config_mod.settings.rag_embeddings_path.strip() or None
    return ensure_vector_index(chunks_path, ep, embedder=embedder)


def vector_index_ready(
    chunks_path: Optional[str] = None,
    embeddings_path: Optional[str] = None,
    chroma_path: Optional[str] = None,
    chroma_collection: Optional[str] = None,
) -> bool:
    return get_active_vector_index(
        chunks_path,
        embeddings_path,
        chroma_path,
        chroma_collection,
    ) is not None


def chroma_ready(
    chroma_path: Optional[str] = None,
    chroma_collection: Optional[str] = None,
) -> bool:
    cp = chroma_path or config_mod.settings.rag_chroma_path.strip() or None
    cc = chroma_collection or config_mod.settings.rag_chroma_collection.strip() or None
    return get_chroma_index(cp, cc) is not None


def clear_all_vector_index_cache() -> None:
    clear_vector_index_cache()
    clear_chroma_index_cache()


def preferred_embedder(index: VectorIndex) -> Embedder:
    return get_embedder(prefer_openai=index.provider == "openai")
