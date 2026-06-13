"""V3.5 — 工作流 YAML 插件命名处理器（复杂逻辑复用）"""

from __future__ import annotations

from typing import Any, Dict, List

from app.session_store import set_last_month
from app.workflows.context import (
    merchant_keyword_from_message,
    month_from_message,
    periods_from_message,
    target_due_day_from_message,
)

ProcessorFn = Any


def _derive_month(ctx: Dict[str, Any]) -> Dict[str, Any]:
    message = ctx["message"]
    session_id = ctx["session_id"]
    month = month_from_message(message)
    set_last_month(session_id, month)
    ctx["vars"]["month"] = month
    ctx["facts"]["month"] = month
    return ctx


def _derive_periods(ctx: Dict[str, Any]) -> Dict[str, Any]:
    periods = periods_from_message(ctx["message"])
    ctx["vars"]["periods"] = periods
    ctx["facts"]["periods"] = periods
    return ctx


def _derive_target_due_day(ctx: Dict[str, Any]) -> Dict[str, Any]:
    day = target_due_day_from_message(ctx["message"])
    ctx["vars"]["target_due_day"] = day
    ctx["facts"]["target_due_day"] = day
    return ctx


def _derive_merchant_keyword(ctx: Dict[str, Any]) -> Dict[str, Any]:
    kw = merchant_keyword_from_message(ctx["message"])
    ctx["vars"]["merchant_keyword"] = kw
    ctx["facts"]["merchant_keyword"] = kw
    return ctx


def _attach_transactions(ctx: Dict[str, Any]) -> Dict[str, Any]:
    tx_result = ctx["facts"].get("transactions_result") or {}
    txs = tx_result.get("transactions") or []
    ctx["facts"]["transactions"] = txs
    ctx["facts"]["transaction_count"] = len(txs)
    return ctx


def _flag_anomalies(ctx: Dict[str, Any]) -> Dict[str, Any]:
    txs = ctx["facts"].get("transactions") or []
    avg = sum(t["amount"] for t in txs) / len(txs) if txs else 0
    flagged: List[Dict[str, Any]] = []
    for t in txs:
        reasons: List[str] = []
        if t["amount"] >= 1000:
            reasons.append("大额消费")
        if "境外" in t.get("merchant", "") or t.get("category") == "境外":
            reasons.append("境外交易")
        if avg and t["amount"] >= avg * 2:
            reasons.append("高于本月均值2倍")
        if reasons:
            flagged.append(
                {
                    "date": t["date"],
                    "merchant": t["merchant"],
                    "amount": t["amount"],
                    "reasons": reasons,
                }
            )
    ctx["facts"]["flagged_transactions"] = flagged
    lines = [
        f"- {f['date']} {f['merchant']} {f['amount']:.2f} 元（{'、'.join(f['reasons'])}）"
        for f in flagged
    ]
    ctx["facts"]["flagged_lines"] = "\n".join(lines)
    return ctx


def _pick_installment_target(ctx: Dict[str, Any]) -> Dict[str, Any]:
    txs = ctx["facts"].get("transactions") or []
    keyword = ctx["facts"].get("merchant_keyword") or ""
    target = next((t for t in txs if "京东" in t.get("merchant", "")), txs[0] if txs else None)
    ctx["facts"]["target_transaction"] = target
    return ctx


def _compute_permission(ctx: Dict[str, Any]) -> Dict[str, Any]:
    rules = ctx["facts"].get("card_rules") or {}
    target_day = ctx["facts"].get("target_due_day") or target_due_day_from_message(ctx["message"])
    allowed_days = rules.get("allowed_days", [])
    permitted = target_day in allowed_days
    ctx["facts"]["permission"] = {
        "target_due_day": target_day,
        "allowed_days": allowed_days,
        "permitted": permitted,
        "note": (
            f"目标还款日 {target_day} 号在允许范围 {allowed_days} 内，符合申请条件。"
            if permitted
            else f"目标还款日 {target_day} 号不在允许范围 {allowed_days} 内。"
        ),
    }
    return ctx


def _prepare_installment_plan(ctx: Dict[str, Any]) -> Dict[str, Any]:
    target = ctx["facts"].get("target_transaction") or {}
    plan = ctx["facts"].get("installment_plan") or {}
    ctx["facts"]["target_amount"] = float(target.get("amount") or 0)
    ctx["facts"]["plan_periods"] = ctx["facts"].get("periods") or plan.get("periods") or 6
    return ctx


PROCESSOR_REGISTRY: Dict[str, ProcessorFn] = {
    "derive_month": _derive_month,
    "derive_periods": _derive_periods,
    "derive_target_due_day": _derive_target_due_day,
    "derive_merchant_keyword": _derive_merchant_keyword,
    "attach_transactions": _attach_transactions,
    "flag_anomalies": _flag_anomalies,
    "pick_installment_target": _pick_installment_target,
    "compute_permission": _compute_permission,
    "prepare_installment_plan": _prepare_installment_plan,
}


def run_processors(names: List[str], ctx: Dict[str, Any]) -> Dict[str, Any]:
    for name in names:
        fn = PROCESSOR_REGISTRY.get(name)
        if fn is None:
            raise ValueError(f"未注册的工作流 processor: {name}")
        ctx = fn(ctx)
    return ctx
