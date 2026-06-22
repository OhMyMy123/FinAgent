"""V4.1.0 — 柜员知识库 chunk 级关键词检索"""

from __future__ import annotations

from typing import List

from app.rag.models import KnowledgeChunk, SearchDocument


def score_chunk(query: str, chunk: KnowledgeChunk) -> float:
    q = query.lower()
    score = 0.0
    title = chunk.title
    if title and title in query:
        score += 5.0
    for kw in chunk.keywords:
        if kw.lower() in q or kw in query:
            score += 3.0
    content = chunk.content
    for token in query:
        if len(token.strip()) >= 2 and token in content:
            score += 0.1
    for part in q.replace("？", "").replace("?", "").split():
        if len(part) >= 2 and part in content.lower():
            score += 1.0
    return score


def search_chunks_keyword(
    query: str,
    chunks: List[KnowledgeChunk],
    top_k: int = 3,
) -> List[SearchDocument]:
    ranked = sorted(chunks, key=lambda c: score_chunk(query, c), reverse=True)
    hits = [c for c in ranked if score_chunk(query, c) > 0][:top_k]
    if not hits and ranked:
        hits = ranked[:1]

    return [
        SearchDocument(
            id=chunk.chunk_id,
            doc_id=chunk.doc_id,
            chunk_id=chunk.chunk_id,
            title=chunk.title,
            category=chunk.category,
            content=chunk.content,
            score=round(score_chunk(query, chunk), 2),
            chunk_index=chunk.chunk_index,
            retrieval_method="keyword",
        )
        for chunk in hits
    ]
