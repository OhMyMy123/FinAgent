"""V3.3 — 信用卡业务规则查询 Tool（本地 Mock 或 Java HTTP）"""

from __future__ import annotations

from typing import Any, Dict

import app.config as config_mod
from app.tools.access_gate import require_tool_access

_LOCAL_RULES = {
    "due_date_change": {
        "rule_type": "due_date_change",
        "title": "还款日调整规则",
        "allowed_days": [5, 10, 15, 20, 25],
        "max_changes_per_year": 1,
        "apply_before_due_days": 7,
        "note": "需在当期账单出账后、还款日前 7 天提交申请；每年最多调整 1 次。",
    },
    "installment": {
        "rule_type": "installment",
        "title": "账单分期规则",
        "min_amount": 500,
        "supported_periods": [3, 6, 9, 12, 18, 24],
        "note": "单笔消费或账单金额需满 500 元方可申请分期。",
    },
}


def _local_query_card_rules(rule_type: str = "due_date_change") -> Dict[str, Any]:
    if rule_type not in _LOCAL_RULES:
        return {"error": f"未知规则类型: {rule_type}", "available": list(_LOCAL_RULES.keys())}
    return dict(_LOCAL_RULES[rule_type])


def query_card_rules(rule_type: str = "due_date_change") -> Dict[str, Any]:
    """查询信用卡业务规则。"""
    denied = require_tool_access("query_card_rules")
    if denied:
        return denied
    if config_mod.settings.java_tools_enabled:
        from app.tools.bill_client import fetch_card_rules

        result = fetch_card_rules(rule_type)
    else:
        result = _local_query_card_rules(rule_type)
    from app.audit.recorder import record_tool_invoke

    record_tool_invoke("query_card_rules", {"rule_type": rule_type})
    return result
