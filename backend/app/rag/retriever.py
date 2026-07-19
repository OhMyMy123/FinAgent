"""V4.1.5 — 柜员 RAG 检索门面（keyword | vector | hybrid + rerank + fallback）"""



from __future__ import annotations



import logging

from typing import Any, Dict, List



import app.config as config_mod

from app.rag.chunker import clear_chunk_cache, load_chunks

from app.rag.embedder import clear_embedder_cache

from app.rag.hybrid_retriever import search_chunks_hybrid

from app.rag.keyword_retriever import search_chunks_keyword

from app.rag.models import SearchDocument, search_result_payload

from app.rag.reranker import apply_rerank, recall_candidate_k

from app.rag.vector_index import (

    chroma_ready,

    clear_all_vector_index_cache,

    vector_index_ready as _vector_index_is_ready,

)

from app.rag.vector_retriever import search_chunks_vector



logger = logging.getLogger(__name__)





def clear_rag_cache() -> None:

    clear_chunk_cache()

    clear_all_vector_index_cache()

    clear_embedder_cache()





def chunk_count() -> int:
    paths = _rag_paths()
    return len(load_chunks(paths["chunks_path"]))





def _rag_paths() -> dict:

    return {

        "chunks_path": config_mod.settings.rag_chunk_path.strip() or None,

        "embeddings_path": config_mod.settings.rag_embeddings_path.strip() or None,

        "chroma_path": config_mod.settings.rag_chroma_path.strip() or None,

        "chroma_collection": config_mod.settings.rag_chroma_collection.strip() or None,

    }





def vector_index_ready_status() -> bool:

    paths = _rag_paths()

    return _vector_index_is_ready(

        paths["chunks_path"],

        paths["embeddings_path"],

        paths["chroma_path"],

        paths["chroma_collection"],

    )





def chroma_index_ready_status() -> bool:

    paths = _rag_paths()

    return chroma_ready(paths["chroma_path"], paths["chroma_collection"])





def _finalize_search_result(

    query: str,

    documents: List[SearchDocument],

    method: str,

    rag_backend: str,

    top_k: int,

) -> Dict[str, Any]:

    """召回候选 → rerank 精排 → API payload。"""

    final_docs, final_method, rerank_applied = apply_rerank(

        query,

        documents,

        top_k=top_k,

        base_method=method,

    )

    return search_result_payload(

        query,

        final_docs,

        retrieval_method=final_method,

        rag_backend=rag_backend,

        rerank_applied=rerank_applied,

    )





def _maybe_keyword_supplement(

    query: str,

    chunks: list,

    vector_docs: List[SearchDocument],

    top_k: int,

    recall_k: int,

) -> tuple[List[SearchDocument], str]:

    """向量 Top1 低于阈值时，用 RRF 与 keyword 融合补位。"""

    min_score = config_mod.settings.rag_vector_min_score

    if vector_docs and vector_docs[0].score >= min_score:

        return vector_docs[:recall_k], "vector"



    keyword_docs = search_chunks_keyword(query, chunks, top_k=recall_k)

    if not keyword_docs:

        return vector_docs[:recall_k], "vector"



    from app.rag.hybrid_retriever import rrf_fuse



    if vector_docs:

        fused = rrf_fuse(keyword_docs, vector_docs, top_k=recall_k)

        return fused, "vector_keyword_supplement"



    return keyword_docs[:recall_k], "keyword_fallback"





def search_knowledge(query: str, top_k: int = 3) -> Dict[str, Any]:

    backend = config_mod.settings.rag_backend

    paths = _rag_paths()

    chunks = list(load_chunks(paths["chunks_path"]))

    recall_k = recall_candidate_k(top_k)



    if backend == "hybrid":

        try:

            documents, method = search_chunks_hybrid(

                query,

                chunks,

                top_k=recall_k,

                **paths,

            )

            if documents:

                return _finalize_search_result(query, documents, method, "hybrid", top_k)

        except Exception as exc:

            logger.warning("Hybrid 检索失败，回退 keyword: %s", exc)



        documents = search_chunks_keyword(query, chunks, top_k=recall_k)

        return _finalize_search_result(query, documents, "keyword_fallback", "hybrid", top_k)



    if backend == "vector":

        try:

            vector_docs = search_chunks_vector(

                query,

                top_k=recall_k,

                chunks_path=paths["chunks_path"],

                embeddings_path=paths["embeddings_path"],

                chroma_path=paths["chroma_path"],

                chroma_collection=paths["chroma_collection"],

            )

            if vector_docs:

                documents, method = _maybe_keyword_supplement(

                    query, chunks, vector_docs, top_k, recall_k

                )

                return _finalize_search_result(query, documents, method, "vector", top_k)

        except Exception as exc:

            logger.warning("向量检索失败，回退 keyword: %s", exc)



        documents = search_chunks_keyword(query, chunks, top_k=recall_k)

        return _finalize_search_result(query, documents, "keyword_fallback", "vector", top_k)



    documents = search_chunks_keyword(query, chunks, top_k=recall_k)

    return _finalize_search_result(query, documents, "keyword", "keyword", top_k)





# 兼容旧 import

vector_index_ready = vector_index_ready_status


