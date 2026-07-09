"""V3.3 — 信用卡分期计算 Tool（本地 JSON 或 Java HTTP）"""

from __future__ import annotations

from typing import Any, Dict

import app.config as config_mod
from app.tools.access_gate import require_tool_access


def _local_calculate_installment(
    amount: float,
    periods: int,
    annual_fee_rate: float = 0.072,
) -> Dict[str, Any]:
    if amount <= 0:
        return {"error": "分期金额必须大于 0"}
    if periods not in (3, 6, 9, 12, 18, 24):
        return {"error": "分期期数仅支持 3/6/9/12/18/24 期", "periods": periods}

    monthly_rate = annual_fee_rate / 12
    total_fee = round(amount * monthly_rate * periods, 2)
    total_repay = round(amount + total_fee, 2)
    monthly_payment = round(total_repay / periods, 2)

    return {
        "principal": round(amount, 2),
        "periods": periods,
        "annual_fee_rate": annual_fee_rate,
        "total_fee": total_fee,
        "total_repay": total_repay,
        "monthly_payment": monthly_payment,
        "fee_desc": f"年化手续费约 {annual_fee_rate * 100:.1f}%",
    }


def calculate_installment(
    amount: float,
    periods: int,
    annual_fee_rate: float = 0.072,
) -> Dict[str, Any]:
    """计算信用卡分期方案（等额本息近似）。"""
    denied = require_tool_access("calculate_installment")
    if denied:
        return denied
    if config_mod.settings.java_tools_enabled:
        from app.tools.bill_client import fetch_calculate_installment

        result = fetch_calculate_installment(amount, periods, annual_fee_rate)
    else:
        result = _local_calculate_installment(amount, periods, annual_fee_rate)
    from app.audit.recorder import record_tool_invoke

    record_tool_invoke(
        "calculate_installment",
        {"amount": amount, "periods": periods, "annual_fee_rate": annual_fee_rate},
    )
    return result
