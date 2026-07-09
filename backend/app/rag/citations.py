"""V4.1.3 — RAG chunk 级引用与 Tool 摘要"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

SNIPPET_MAX_LEN = 120


def make_snippet(content: str, max_len: int = SNIPPET_MAX_LEN) -> str:
    text = (content or "").strip().replace("\n", " ")
    if len(text) <= max_len:
        return text
    return text[: max_len - 1] + "…"


def doc_to_citation(doc: Dict[str, Any]) -> Dict[str, Any]:
    """将 SearchDocument API dict 转为 CitationRecord 字段。"""
    chunk_id = doc.get("chunk_id") or doc.get("id") or ""
    return {
        "id": doc.get("id") or chunk_id,
        "title": doc.get("title", ""),
        "category": doc.get("category", ""),
        "doc_id": doc.get("doc_id", ""),
        "chunk_id": chunk_id,
        "score": doc.get("score"),
        "retrieval_method": doc.get("retrieval_method", ""),
        "snippet": make_snippet(doc.get("content", "")),
    }


def documents_to_citations(docs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen: set[str] = set()
    out: List[Dict[str, Any]] = []
    for doc in docs:
        cid = doc.get("chunk_id") or doc.get("id") or ""
        if cid and cid in seen:
            continue
        if cid:
            seen.add(cid)
        out.append(doc_to_citation(doc))
    return out


def extract_rag_meta(data: Dict[str, Any]) -> Dict[str, Any]:
    docs = data.get("documents") or []
    return {
        "rag_backend": data.get("rag_backend", ""),
        "retrieval_method": data.get("retrieval_method", ""),
        "rerank_applied": data.get("rerank_applied", False),
        "count": data.get("count", len(docs)),
        "top_chunk_ids": [d.get("chunk_id") or d.get("id", "") for d in docs[:3]],
        "top_doc_ids": list(
            dict.fromkeys(d.get("doc_id", "") for d in docs[:3] if d.get("doc_id"))
        ),
        "top_documents": [
            {
                "chunk_id": d.get("chunk_id") or d.get("id", ""),
                "doc_id": d.get("doc_id", ""),
                "title": d.get("title", ""),
                "content": d.get("content", ""),
            }
            for d in docs[:3]
        ],
    }


def parse_kb_tool_payload(raw: str) -> tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return [], None
    docs = data.get("documents") or []
    if not docs:
        return [], None
    return documents_to_citations(docs), extract_rag_meta(data)


def summarize_rag_tool_result(raw: str) -> str:
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return raw[:200]

    docs = data.get("documents") or []
    if not docs:
        return "未命中知识库"

    method = data.get("retrieval_method", "")
    backend = data.get("rag_backend", "")
    parts: List[str] = []
    for doc in docs[:3]:
        chunk_id = doc.get("chunk_id") or doc.get("id", "?")
        title = doc.get("title", "")
        score = doc.get("score")
        doc_method = doc.get("retrieval_method") or method
        line = f"{chunk_id}「{title}」"
        if score is not None:
            if isinstance(score, float):
                line += f" score={score:.2f}"
            else:
                line += f" score={score}"
        if doc_method:
            line += f" ({doc_method})"
        parts.append(line)

    header = f"命中 {len(docs)} 条"
    if backend or method:
        header += f" · backend={backend or '?'}"
        if method:
            header += f" · method={method}"
    if data.get("rerank_applied"):
        header += " · rerank=on"
    return header + "：" + "；".join(parts)
