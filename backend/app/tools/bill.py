"""信用卡账单 / 交易 Tool — 本地 JSON 或 V3.1 Java HTTP 远程调用"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

import app.config as config_mod
from app.tools.access_gate import require_tool_access

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "mock_bills.json"


def _load_data() -> Dict[str, Any]:
    with open(DATA_PATH, encoding="utf-8") as f:
        return json.load(f)


def _local_get_bill_summary(month: str) -> Dict[str, Any]:
    data = _load_data()
    bill = data["bills"].get(month)
    if not bill:
        return {"error": f"未找到 {month} 的账单记录", "available_months": list(data["bills"].keys())}

    return {
        "user_name": data["user_name"],
        "card_last4": data["card_last4"],
        "month": month,
        "total_amount": bill["total_amount"],
        "min_payment": bill["min_payment"],
        "due_date": bill["due_date"],
        "credit_limit": data["credit_limit"],
        "used_limit": bill["used_limit"],
    }


def _local_list_transactions(
    month: str,
    min_amount: float = 0,
    limit: int = 20,
    merchant_keyword: str = "",
) -> Dict[str, Any]:
    data = _load_data()
    txs = data["transactions"].get(month, [])
    filtered = [t for t in txs if t["amount"] >= min_amount]
    if merchant_keyword:
        kw = merchant_keyword.lower()
        filtered = [
            t
            for t in filtered
            if kw in t.get("merchant", "").lower() or kw in t.get("category", "").lower()
        ]
    filtered = sorted(filtered, key=lambda x: x["amount"], reverse=True)[:limit]

    return {
        "month": month,
        "min_amount": min_amount,
        "merchant_keyword": merchant_keyword,
        "count": len(filtered),
        "transactions": filtered,
    }


def get_bill_summary(month: str) -> Dict[str, Any]:
    """查询指定月份信用卡账单概览。"""
    denied = require_tool_access("get_bill_summary")
    if denied:
        return denied
    if config_mod.settings.java_tools_enabled:
        from app.tools.bill_client import fetch_bill_summary

        result = fetch_bill_summary(month)
    else:
        result = _local_get_bill_summary(month)
    from app.audit.recorder import record_tool_invoke

    record_tool_invoke("get_bill_summary", {"month": month})
    return result


def list_transactions(
    month: str,
    min_amount: float = 0,
    limit: int = 20,
    merchant_keyword: str = "",
) -> Dict[str, Any]:
    """查询指定月份交易明细，可按最低金额或商户关键词筛选。"""
    denied = require_tool_access("list_transactions")
    if denied:
        return denied
    if config_mod.settings.java_tools_enabled:
        from app.tools.bill_client import fetch_list_transactions

        result = fetch_list_transactions(month, min_amount, limit, merchant_keyword)
    else:
        result = _local_list_transactions(month, min_amount, limit, merchant_keyword)
    from app.audit.recorder import record_tool_invoke

    record_tool_invoke(
        "list_transactions",
        {
            "month": month,
            "min_amount": min_amount,
            "limit": limit,
            "merchant_keyword": merchant_keyword,
        },
    )
    return result
