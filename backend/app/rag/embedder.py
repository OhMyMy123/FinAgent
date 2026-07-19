"""V4.1.1 — 柜员 RAG Embedding（OpenAI 兼容 API / 离线 hash）"""

from __future__ import annotations

import hashlib
import logging
import math
from functools import lru_cache
from typing import List, Protocol

import app.config as config_mod

logger = logging.getLogger(__name__)

HASH_EMBED_DIM = 64


class Embedder(Protocol):
    provider: str
    model: str

    def embed_query(self, text: str) -> List[float]:
        ...

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        ...


def _normalize(vec: List[float]) -> List[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 0:
        return vec
    return [v / norm for v in vec]


def hash_embed_text(text: str, dim: int = HASH_EMBED_DIM) -> List[float]:
    """确定性伪向量（无 API Key 时建索引/CI 用，无语义 paraphrase 能力）。"""
    seed = hashlib.sha256(text.strip().encode("utf-8")).digest()
    vec: List[float] = []
    for i in range(dim):
        b = seed[i % len(seed)]
        vec.append((b / 127.5) - 1.0)
    return _normalize(vec)


class HashEmbedder:
    provider = "hash"
    model = f"hash-{HASH_EMBED_DIM}"

    def embed_query(self, text: str) -> List[float]:
        return hash_embed_text(text)

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return [hash_embed_text(t) for t in texts]


@lru_cache(maxsize=1)
def _get_openai_client():
    from openai import OpenAI

    return OpenAI(
        api_key=config_mod.settings.openai_api_key,
        base_url=config_mod.settings.openai_base_url,
    )


def _embed_with_openai_client(texts: List[str]) -> List[List[float]]:
    if not texts:
        return []
    client = _get_openai_client()
    model = config_mod.settings.rag_embedding_model_resolved
    # 百炼 embedding 单次最多约 10 条；OpenAI 可更大，统一用 10 最稳
    batch_size = 10
    all_vectors: List[List[float]] = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        response = client.embeddings.create(model=model, input=batch)
        ordered = sorted(response.data, key=lambda item: item.index)
        all_vectors.extend(item.embedding for item in ordered)
    return all_vectors


class OpenAIEmbedder:
    provider = "openai"

    @property
    def model(self) -> str:
        return config_mod.settings.rag_embedding_model_resolved

    def embed_query(self, text: str) -> List[float]:
        return _embed_with_openai_client([text])[0]

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return _embed_with_openai_client(texts)


def get_embedder(*, prefer_openai: bool | None = None) -> Embedder:
    use_openai = prefer_openai
    if use_openai is None:
        use_openai = config_mod.settings.rag_embedding_provider_resolved == "openai"
    if use_openai and config_mod.settings.openai_api_key.strip():
        return OpenAIEmbedder()
    return HashEmbedder()


def clear_embedder_cache() -> None:
    _get_openai_client.cache_clear()
