"""V4.1.0 — 柜员 RAG 数据模型"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List


@dataclass
class KnowledgeChunk:
    """知识库最小检索单元（chunk）。"""

    doc_id: str
    chunk_id: str
    title: str
    category: str
    content: str
    keywords: List[str] = field(default_factory=list)
    chunk_index: int = 0
    char_start: int = 0
    char_end: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SearchDocument:
    """对外 Tool / API 文档条目（基于 chunk）。"""

    id: str
    doc_id: str
    chunk_id: str
    title: str
    category: str
    content: str
    score: float
    chunk_index: int = 0
    retrieval_method: str = "keyword"
    recall_score: float | None = None

    def to_api_dict(self) -> Dict[str, Any]:
        payload = {
            "id": self.id,
            "doc_id": self.doc_id,
            "chunk_id": self.chunk_id,
            "title": self.title,
            "category": self.category,
            "content": self.content,
            "score": self.score,
            "chunk_index": self.chunk_index,
            "retrieval_method": self.retrieval_method,
        }
        if self.recall_score is not None:
            payload["recall_score"] = self.recall_score
        return payload


def search_result_payload(
    query: str,
    documents: List[SearchDocument],
    *,
    retrieval_method: str = "keyword",
    rag_backend: str = "keyword",
    rerank_applied: bool = False,
) -> Dict[str, Any]:
    return {
        "query": query,
        "count": len(documents),
        "rag_backend": rag_backend,
        "retrieval_method": retrieval_method,
        "rerank_applied": rerank_applied,
        "documents": [d.to_api_dict() for d in documents],
    }
