"""V4.1.2 — 柜员 RAG Chroma 持久化向量索引"""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.rag.chunker import DEFAULT_CHUNKS_PATH, load_chunks
from app.rag.embedder import Embedder, get_embedder
from app.rag.models import KnowledgeChunk
from app.rag.vector_store import build_vectors_for_chunks

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DEFAULT_CHROMA_PATH = DATA_DIR / "chroma_teller"
DEFAULT_CHROMA_COLLECTION = "teller_kb"


def _chunk_metadata(chunk: KnowledgeChunk) -> Dict[str, str | int]:
    return {
        "doc_id": chunk.doc_id,
        "title": chunk.title,
        "category": chunk.category,
        "chunk_index": chunk.chunk_index,
    }


def _chunk_document_text(chunk: KnowledgeChunk) -> str:
    return f"{chunk.title}\n{chunk.content}"


class ChromaVectorIndex:
    """Chroma 持久化向量索引（与 ChunkVectorIndex 相同 search 接口）。"""

    def __init__(
        self,
        collection,
        chunks_by_id: Dict[str, KnowledgeChunk],
        *,
        provider: str,
        model: str,
    ) -> None:
        self._collection = collection
        self.chunks_by_id = chunks_by_id
        self.provider = provider
        self.model = model

    @property
    def count(self) -> int:
        return int(self._collection.count())

    def search(
        self,
        query_vector: List[float],
        top_k: int = 3,
    ) -> List[Tuple[KnowledgeChunk, float]]:
        if self.count <= 0:
            return []
        n = min(top_k, self.count)
        raw = self._collection.query(
            query_embeddings=[query_vector],
            n_results=n,
            include=["distances"],
        )
        ids = (raw.get("ids") or [[]])[0]
        distances = (raw.get("distances") or [[]])[0]
        hits: List[Tuple[KnowledgeChunk, float]] = []
        for cid, dist in zip(ids, distances):
            chunk = self.chunks_by_id.get(cid)
            if chunk is None:
                continue
            # cosine distance in [0, 2] → similarity in [0, 1]
            score = max(0.0, 1.0 - float(dist) / 2.0)
            hits.append((chunk, score))
        return hits


def _get_client(path: Path):
    import chromadb

    path.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(path))


def rebuild_chroma_index(
    chunks: List[KnowledgeChunk],
    embedder: Embedder,
    *,
    chroma_path: Optional[Path] = None,
    collection_name: Optional[str] = None,
) -> ChromaVectorIndex:
    path = chroma_path or DEFAULT_CHROMA_PATH
    name = collection_name or DEFAULT_CHROMA_COLLECTION
    client = _get_client(path)
    try:
        client.delete_collection(name)
    except Exception:
        pass

    collection = client.create_collection(
        name=name,
        metadata={"hnsw:space": "cosine", "provider": embedder.provider, "model": embedder.model},
    )
    ids = [c.chunk_id for c in chunks]
    documents = [_chunk_document_text(c) for c in chunks]
    metadatas = [_chunk_metadata(c) for c in chunks]
    embeddings = embedder.embed_documents(documents)
    collection.add(ids=ids, embeddings=embeddings, documents=documents, metadatas=metadatas)
    clear_chroma_index_cache()
    loaded = get_chroma_index(str(path), name, chunks_path=None)
    if loaded is None:
        raise RuntimeError("Chroma 索引加载失败")
    return loaded


@lru_cache(maxsize=4)
def _load_chroma_cached(chroma_path: str, collection_name: str, chunks_path: str) -> Optional[ChromaVectorIndex]:
    path = Path(chroma_path) if chroma_path else DEFAULT_CHROMA_PATH
    name = collection_name or DEFAULT_CHROMA_COLLECTION
    chunk_path = chunks_path or str(DEFAULT_CHUNKS_PATH)
    if not path.is_dir():
        return None

    try:
        client = _get_client(path)
        collection = client.get_collection(name)
    except Exception:
        return None

    if collection.count() <= 0:
        return None

    meta = collection.metadata or {}
    provider = str(meta.get("provider", "openai"))
    model = str(meta.get("model", "unknown"))
    chunks = list(load_chunks(chunk_path or None))
    chunks_by_id = {c.chunk_id: c for c in chunks}
    return ChromaVectorIndex(collection, chunks_by_id, provider=provider, model=model)


def get_chroma_index(
    chroma_path: Optional[str] = None,
    collection_name: Optional[str] = None,
    chunks_path: Optional[str] = None,
) -> Optional[ChromaVectorIndex]:
    cp = chroma_path or str(DEFAULT_CHROMA_PATH)
    cn = collection_name or DEFAULT_CHROMA_COLLECTION
    ck = chunks_path or ""
    return _load_chroma_cached(cp, cn, ck)


def ensure_chroma_index(
    chroma_path: Optional[str] = None,
    collection_name: Optional[str] = None,
    chunks_path: Optional[str] = None,
    *,
    embedder: Optional[Embedder] = None,
) -> ChromaVectorIndex:
    idx = get_chroma_index(chroma_path, collection_name, chunks_path)
    if idx is not None:
        return idx

    chunks = list(load_chunks(chunks_path or None))
    if not chunks:
        raise RuntimeError("无 chunk 可建立 Chroma 索引")

    emb = embedder or get_embedder()
    path = Path(chroma_path) if chroma_path else DEFAULT_CHROMA_PATH
    name = collection_name or DEFAULT_CHROMA_COLLECTION
    return rebuild_chroma_index(chunks, emb, chroma_path=path, collection_name=name)


def chroma_index_ready(
    chroma_path: Optional[str] = None,
    collection_name: Optional[str] = None,
) -> bool:
    return get_chroma_index(chroma_path, collection_name) is not None


def clear_chroma_index_cache() -> None:
    _load_chroma_cached.cache_clear()
