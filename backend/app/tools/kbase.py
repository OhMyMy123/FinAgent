"""柜员知识库 Tool 封装"""

from typing import Any, Dict

from app.rag.retriever import search_knowledge


def search_teller_knowledge(query: str, top_k: int = 3) -> Dict[str, Any]:
    return search_knowledge(query, top_k=top_k)
