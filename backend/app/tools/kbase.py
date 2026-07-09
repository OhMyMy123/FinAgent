"""柜员知识库 Tool 封装"""

from typing import Any, Dict

from app.rag.retriever import search_knowledge
from app.tools.access_gate import require_tool_access


def search_teller_knowledge(query: str, top_k: int = 3) -> Dict[str, Any]:
    denied = require_tool_access("search_teller_knowledge")
    if denied:
        return denied
    result = search_knowledge(query, top_k=top_k)
    from app.audit.recorder import record_tool_invoke

    record_tool_invoke("search_teller_knowledge", {"query": query, "top_k": top_k})
    return result
