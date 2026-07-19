"""柜员知识库 Tool 封装"""

from typing import Any, Dict

from app.rag.agentic import search_with_agentic
from app.tools.access_gate import require_tool_access


def search_teller_knowledge(query: str, top_k: int = 3) -> Dict[str, Any]:
    from app.observability import observe_span, update_span_output

    denied = require_tool_access("search_teller_knowledge")
    if denied:
        return denied
    with observe_span(
        "rag.search_teller_knowledge",
        as_type="retriever",
        input={"query": query, "top_k": top_k},
    ) as obs:
        result = search_with_agentic(query, top_k=top_k)
        docs = result.get("documents") if isinstance(result, dict) else None
        update_span_output(
            obs,
            {
                "retrieval_method": result.get("retrieval_method") if isinstance(result, dict) else None,
                "doc_count": len(docs) if isinstance(docs, list) else 0,
                "agentic_rewritten": result.get("agentic_rewritten") if isinstance(result, dict) else False,
                "rewrite_count": result.get("rewrite_count") if isinstance(result, dict) else 0,
            },
        )
        from app.audit.recorder import record_tool_invoke

        record_tool_invoke("search_teller_knowledge", {"query": query, "top_k": top_k})
        return result
