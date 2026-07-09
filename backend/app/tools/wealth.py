"""理财产品 Mock Tool"""

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List

from app.tools.access_gate import require_tool_access

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "wealth_products.json"


@lru_cache(maxsize=1)
def _load_products() -> List[Dict[str, Any]]:
    with open(DATA_PATH, encoding="utf-8") as f:
        return json.load(f)["products"]


def search_wealth_products(
    query: str = "",
    risk_level: str = "",
    limit: int = 3,
) -> Dict[str, Any]:
    """检索理财产品（Mock）。"""
    denied = require_tool_access("search_wealth_products")
    if denied:
        return denied
    products = _load_products()
    filtered = products

    if risk_level:
        rl = risk_level.lower()
        filtered = [
            p
            for p in filtered
            if rl in p.get("risk_label", "").lower()
            or rl in p.get("risk_level", "").lower()
            or risk_level in p.get("name", "")
        ]

    if query:
        q = query.lower()
        scored = []
        for p in filtered:
            score = 0
            blob = f"{p.get('name', '')} {p.get('category', '')} {p.get('risk_label', '')}"
            if q in blob.lower():
                score += 2
            for token in ["余额宝", "货币", "基金", "稳健", "平衡"]:
                if token in query and token in blob:
                    score += 1
            if score > 0:
                scored.append((score, p))
        filtered = [p for _, p in sorted(scored, key=lambda x: -x[0])] if scored else filtered

    result = filtered[:limit]
    payload = {
        "query": query,
        "risk_level": risk_level,
        "count": len(result),
        "products": result,
    }
    from app.audit.recorder import record_tool_invoke

    record_tool_invoke(
        "search_wealth_products",
        {"query": query, "risk_level": risk_level, "limit": limit},
    )
    return payload
