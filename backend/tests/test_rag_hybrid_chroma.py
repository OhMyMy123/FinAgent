"""V4.1.2 — 柜员 RAG Hybrid + Chroma 测试"""

from __future__ import annotations

from app.rag.chunker import load_chunks
from app.rag.embedder import HashEmbedder
from app.rag.hybrid_retriever import rrf_fuse, search_chunks_hybrid
from app.rag.keyword_retriever import search_chunks_keyword
from app.rag.models import SearchDocument
from app.rag.chroma_store import rebuild_chroma_index
from app.rag.vector_index import chroma_ready, get_active_vector_index
from app.rag.vector_retriever import search_chunks_vector
from app.tools.kbase import search_teller_knowledge
from tests.conftest import make_test_settings


def test_rrf_fuse_prefers_both_lists():
    kw = [
        SearchDocument(
            id="a#0",
            doc_id="a",
            chunk_id="a#0",
            title="A",
            category="c",
            content="alpha",
            score=5.0,
            retrieval_method="keyword",
        ),
        SearchDocument(
            id="b#0",
            doc_id="b",
            chunk_id="b#0",
            title="B",
            category="c",
            content="beta",
            score=3.0,
            retrieval_method="keyword",
        ),
    ]
    vec = [
        SearchDocument(
            id="b#0",
            doc_id="b",
            chunk_id="b#0",
            title="B",
            category="c",
            content="beta",
            score=0.9,
            retrieval_method="vector",
        ),
        SearchDocument(
            id="c#0",
            doc_id="c",
            chunk_id="c#0",
            title="C",
            category="c",
            content="gamma",
            score=0.8,
            retrieval_method="vector",
        ),
    ]
    fused = rrf_fuse(kw, vec, top_k=2, rrf_k=60)
    assert len(fused) == 2
    assert fused[0].chunk_id == "b#0"
    assert fused[0].retrieval_method == "hybrid"


def test_chroma_build_and_search(tmp_path, monkeypatch):
    import app.config as config_mod
    from app.rag.retriever import clear_rag_cache

    chroma_dir = tmp_path / "chroma"
    chunks = list(load_chunks())[:3]
    embedder = HashEmbedder()
    rebuild_chroma_index(
        chunks,
        embedder,
        chroma_path=chroma_dir,
        collection_name="test_kb",
    )

    s = make_test_settings()
    s.rag_vector_store = "chroma"
    s.rag_chroma_path = str(chroma_dir)
    s.rag_chroma_collection = "test_kb"
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    clear_rag_cache()

    assert chroma_ready(str(chroma_dir), "test_kb")
    idx = get_active_vector_index(chroma_path=str(chroma_dir), chroma_collection="test_kb")
    assert idx is not None
    assert idx.count == 3

    docs = search_chunks_vector("大额取款预约", top_k=1, chroma_path=str(chroma_dir), chroma_collection="test_kb")
    assert docs
    assert docs[0].retrieval_method == "vector"


def test_hybrid_search_backend(monkeypatch, tmp_path):
    import app.config as config_mod
    from app.rag.retriever import clear_rag_cache

    chunks = list(load_chunks())
    embedder = HashEmbedder()
    emb_path = tmp_path / "emb.json"
    from app.rag.vector_store import build_vectors_for_chunks, write_embeddings_file

    vectors = build_vectors_for_chunks(chunks, embedder)
    write_embeddings_file(
        chunks,
        vectors,
        provider=embedder.provider,
        model=embedder.model,
        output_path=emb_path,
    )

    s = make_test_settings()
    s.rag_backend = "hybrid"
    s.rag_vector_store = "json"
    s.rag_embeddings_path = str(emb_path)
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    clear_rag_cache()

    result = search_teller_knowledge("大额取款需要预约吗？", top_k=2)
    assert result["rag_backend"] == "hybrid"
    assert result["retrieval_method"] in (
        "hybrid",
        "hybrid_keyword_fallback",
        "hybrid_rerank",
    )
    assert result.get("rerank_applied") is True
    assert result["documents"]
    assert result["documents"][0]["chunk_id"] == "kb_001#0"


def test_hybrid_vector_failure_fallback_keyword(monkeypatch):
    import app.config as config_mod
    from app.rag.retriever import clear_rag_cache

    s = make_test_settings()
    s.rag_backend = "hybrid"
    s.rag_vector_store = "json"
    s.rag_embeddings_path = "/nonexistent/embeddings.json"
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    clear_rag_cache()

    monkeypatch.setattr(
        "app.rag.vector_retriever.ensure_active_vector_index",
        lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("boom")),
    )

    chunks = list(load_chunks())
    docs, method = search_chunks_hybrid("大额取款需要预约吗？", chunks, top_k=2)
    assert method == "hybrid_keyword_fallback"
    assert docs[0].chunk_id == "kb_001#0"


def test_v412_health_fields(client, mock_mode):
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["version"] == "4.5.0"
    assert data["rag_vector_store"] == "json"
    assert data["rag_vector_ready"] is True
    assert "rag_chroma_ready" in data
