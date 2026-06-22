"""V4.1.1 — 柜员 RAG 内存向量索引（JSON 持久化；Chroma 留 V4.1.2）"""

from __future__ import annotations

import json
import logging
import math
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.rag.chunker import DEFAULT_CHUNKS_PATH, load_chunks
from app.rag.embedder import Embedder, get_embedder
from app.rag.models import KnowledgeChunk

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DEFAULT_EMBEDDINGS_PATH = DATA_DIR / "teller_kb_embeddings.json"


def _cosine(a: List[float], b: List[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 0 or nb <= 0:
        return 0.0
    return dot / (na * nb)


class ChunkVectorIndex:
    def __init__(
        self,
        chunks: List[KnowledgeChunk],
        vectors: Dict[str, List[float]],
        *,
        provider: str,
        model: str,
    ) -> None:
        self.chunks = chunks
        self.vectors = vectors
        self.provider = provider
        self.model = model
        self._by_id = {c.chunk_id: c for c in chunks}

    def search(
        self,
        query_vector: List[float],
        top_k: int = 3,
    ) -> List[Tuple[KnowledgeChunk, float]]:
        scored: List[Tuple[KnowledgeChunk, float]] = []
        for chunk in self.chunks:
            vec = self.vectors.get(chunk.chunk_id)
            if not vec:
                continue
            scored.append((chunk, _cosine(query_vector, vec)))
        scored.sort(key=lambda item: item[1], reverse=True)
        return scored[:top_k]


def write_embeddings_file(
    chunks: List[KnowledgeChunk],
    vectors: Dict[str, List[float]],
    *,
    provider: str,
    model: str,
    output_path: Optional[Path] = None,
) -> Path:
    path = output_path or DEFAULT_EMBEDDINGS_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "provider": provider,
        "model": model,
        "entries": [
            {"chunk_id": cid, "embedding": vec}
            for cid, vec in sorted(vectors.items())
        ],
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    return path


def build_vectors_for_chunks(
    chunks: List[KnowledgeChunk],
    embedder: Embedder,
) -> Dict[str, List[float]]:
    texts = [f"{c.title}\n{c.content}" for c in chunks]
    embeddings = embedder.embed_documents(texts)
    return {chunk.chunk_id: vec for chunk, vec in zip(chunks, embeddings)}


@lru_cache(maxsize=1)
def _load_index_cached(chunks_path: str, embeddings_path: str) -> Optional[ChunkVectorIndex]:
    emb_path = Path(embeddings_path) if embeddings_path else DEFAULT_EMBEDDINGS_PATH
    chunk_path = chunks_path or str(DEFAULT_CHUNKS_PATH)
    chunks = list(load_chunks(chunk_path or None))

    if emb_path.is_file():
        with open(emb_path, encoding="utf-8") as f:
            raw = json.load(f)
        provider = str(raw.get("provider", "hash"))
        model = str(raw.get("model", "unknown"))
        vectors = {e["chunk_id"]: e["embedding"] for e in raw.get("entries", [])}
        if vectors:
            return ChunkVectorIndex(chunks, vectors, provider=provider, model=model)

    return None


def get_vector_index(
    chunks_path: Optional[str] = None,
    embeddings_path: Optional[str] = None,
) -> Optional[ChunkVectorIndex]:
    cp = chunks_path or ""
    ep = embeddings_path or str(DEFAULT_EMBEDDINGS_PATH)
    return _load_index_cached(cp, ep)


def ensure_vector_index(
    chunks_path: Optional[str] = None,
    embeddings_path: Optional[str] = None,
    *,
    embedder: Optional[Embedder] = None,
) -> ChunkVectorIndex:
    ep = Path(embeddings_path) if embeddings_path else DEFAULT_EMBEDDINGS_PATH
    index = get_vector_index(chunks_path, str(ep))
    if index is not None:
        return index

    chunks = list(load_chunks(chunks_path or None))
    if not chunks:
        raise RuntimeError("无 chunk 可建立向量索引")

    emb = embedder or get_embedder()
    vectors = build_vectors_for_chunks(chunks, emb)
    write_embeddings_file(chunks, vectors, provider=emb.provider, model=emb.model, output_path=ep)
    clear_vector_index_cache()
    loaded = get_vector_index(chunks_path, str(ep))
    if loaded is None:
        raise RuntimeError("向量索引加载失败")
    return loaded


def clear_vector_index_cache() -> None:
    _load_index_cached.cache_clear()
