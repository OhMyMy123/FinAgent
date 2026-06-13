"""柜员知识库检索 — 轻量关键词 + 标题匹配（V1 无需向量库）"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List

KB_PATH = Path(__file__).resolve().parent.parent / "data" / "teller_kb.json"


@lru_cache(maxsize=1)
def _load_kb() -> List[Dict[str, Any]]:
    with open(KB_PATH, encoding="utf-8") as f:
        return json.load(f)


def _score_doc(query: str, doc: Dict[str, Any]) -> float:
    q = query.lower()
    score = 0.0
    title = doc.get("title", "")
    if title and title in query:
        score += 5.0
    for kw in doc.get("keywords", []):
        if kw.lower() in q or kw in query:
            score += 3.0
    content = doc.get("content", "")
    for token in query:
        if len(token.strip()) >= 2 and token in content:
            score += 0.1
    for part in q.replace("？", "").replace("?", "").split():
        if len(part) >= 2 and part in content.lower():
            score += 1.0
    return score


def search_knowledge(query: str, top_k: int = 3) -> Dict[str, Any]:
    docs = _load_kb()
    ranked = sorted(docs, key=lambda d: _score_doc(query, d), reverse=True)
    hits = [d for d in ranked if _score_doc(query, d) > 0][:top_k]
    if not hits and ranked:
        hits = ranked[:1]
    return {
        "query": query,
        "count": len(hits),
        "documents": [
            {
                "id": d["id"],
                "title": d["title"],
                "category": d.get("category", ""),
                "content": d["content"],
                "score": round(_score_doc(query, d), 2),
            }
            for d in hits
        ],
    }
