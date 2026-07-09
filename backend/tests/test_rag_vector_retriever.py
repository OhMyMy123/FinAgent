"""V4.1.1 — 柜员 RAG chunk 级向量检索测试"""

from __future__ import annotations

from app.rag.chunker import load_chunks
from app.rag.embedder import HashEmbedder
from app.rag.models import KnowledgeChunk
from app.rag.vector_retriever import search_chunks_vector
from app.rag.vector_store import (
    ChunkVectorIndex,
    build_vectors_for_chunks,
    ensure_vector_index,
    write_embeddings_file,
)
from app.tools.kbase import search_teller_knowledge


class _FixedEmbedder:
    provider = "test"
    model = "fixed"

    def __init__(self, query_vector: list[float]) -> None:
        self._query_vector = query_vector

    def embed_query(self, text: str) -> list[float]:
        return self._query_vector

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError


def test_chunk_vector_index_cosine_ranking():
    chunks = [
        KnowledgeChunk(
            doc_id="d1",
            chunk_id="d1#0",
            title="A",
            category="c",
            content="alpha",
        ),
        KnowledgeChunk(
            doc_id="d2",
            chunk_id="d2#0",
            title="B",
            category="c",
            content="beta",
        ),
    ]
    vectors = {
        "d1#0": [1.0, 0.0],
        "d2#0": [0.0, 1.0],
    }
    index = ChunkVectorIndex(chunks, vectors, provider="test", model="test")
    hits = index.search([0.9, 0.1], top_k=1)
    assert hits[0][0].chunk_id == "d1#0"
    assert hits[0][1] > 0.99


def test_search_chunks_vector_with_mock_embedder():
    chunks = list(load_chunks())
    target = next(c for c in chunks if c.chunk_id == "kb_001#0")
    embedder = HashEmbedder()
    vectors = build_vectors_for_chunks([target], embedder)
    target_vec = vectors[target.chunk_id]

    index = ChunkVectorIndex([target], vectors, provider="hash", model=embedder.model)
    mock = _FixedEmbedder(target_vec)
    docs = search_chunks_vector("任意 paraphrase", top_k=1, index=index, embedder=mock)
    assert docs
    assert docs[0].chunk_id == "kb_001#0"
    assert docs[0].retrieval_method == "vector"


def test_build_and_load_embeddings_json(tmp_path):
    chunks = list(load_chunks())[:2]
    embedder = HashEmbedder()
    vectors = build_vectors_for_chunks(chunks, embedder)
    emb_path = tmp_path / "emb.json"
    write_embeddings_file(
        chunks,
        vectors,
        provider=embedder.provider,
        model=embedder.model,
        output_path=emb_path,
    )

    index = ensure_vector_index(embeddings_path=str(emb_path), embedder=embedder)
    assert len(index.vectors) == 2
    assert len(index.chunks) >= 2


def test_search_knowledge_vector_backend(monkeypatch, tmp_path):
    import app.config as config_mod
    from app.rag.retriever import clear_rag_cache

    chunks = list(load_chunks())
    embedder = HashEmbedder()
    vectors = build_vectors_for_chunks(chunks, embedder)
    emb_path = tmp_path / "teller_kb_embeddings.json"
    write_embeddings_file(
        chunks,
        vectors,
        provider=embedder.provider,
        model=embedder.model,
        output_path=emb_path,
    )

    s = config_mod.Settings()
    s.rag_backend = "vector"
    s.rag_embeddings_path = str(emb_path)
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    clear_rag_cache()

    target = next(c for c in chunks if c.chunk_id == "kb_001#0")
    target_vec = vectors[target.chunk_id]

    class _QueryEmbedder(HashEmbedder):
        def embed_query(self, text: str) -> list[float]:
            return target_vec

    monkeypatch.setattr("app.rag.vector_retriever.get_embedder", lambda **_: _QueryEmbedder())

    result = search_teller_knowledge("取现超过五万需要预约吗", top_k=2)
    assert result["rag_backend"] == "vector"
    assert result["retrieval_method"] == "vector"
    assert result["documents"][0]["chunk_id"] == "kb_001#0"
    assert result["documents"][0]["retrieval_method"] == "vector"


def test_vector_fallback_to_keyword(monkeypatch):
    import app.config as config_mod
    from app.rag.retriever import clear_rag_cache

    s = config_mod.Settings()
    s.rag_backend = "vector"
    s.rag_embeddings_path = "/nonexistent/embeddings.json"
    s.openai_api_key = ""
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    clear_rag_cache()

    monkeypatch.setattr(
        "app.rag.vector_retriever.ensure_vector_index",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("boom")),
    )

    result = search_teller_knowledge("大额取款需要预约吗？", top_k=2)
    assert result["rag_backend"] == "vector"
    assert result["retrieval_method"] == "keyword_fallback"
    assert result["documents"][0]["retrieval_method"] == "keyword"


def test_v411_health_rag_vector_fields(client, mock_mode):
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["version"] == "4.5.0"
    assert data["rag_backend"] == "keyword"
    assert data["rag_chunk_count"] >= 6
    assert data["rag_vector_ready"] is True
