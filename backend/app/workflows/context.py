"""V3.5 — 工作流 YAML 插件上下文与模板解析"""

from __future__ import annotations

import re
from typing import Any, Dict

DEFAULT_MONTH = "2026-05"
DEFAULT_DISCLAIMER = "以上信息仅供参考，具体以账单为准。"


def month_from_message(message: str) -> str:
    m = re.search(r"20\d{2}[-/年](\d{1,2})", message)
    if m:
        year = re.search(r"(20\d{2})", message)
        y = year.group(1) if year else "2026"
        return f"{y}-{int(m.group(1)):02d}"
    if any(k in message for k in ["这月", "本月", "这个月"]):
        return DEFAULT_MONTH
    if "上月" in message or "上个月" in message:
        return "2026-04"
    return DEFAULT_MONTH


def periods_from_message(message: str) -> int:
    m = re.search(r"(\d+)\s*期", message)
    if m:
        val = int(m.group(1))
        if val in (3, 6, 9, 12, 18, 24):
            return val
    if "六" in message or "6" in message:
        return 6
    return 6


def target_due_day_from_message(message: str) -> int:
    m = re.search(r"(\d{1,2})\s*号", message)
    if m:
        return int(m.group(1))
    if "15" in message:
        return 15
    return 15


def merchant_keyword_from_message(message: str) -> str:
    return "京东" if "京东" in message else ""


def get_path(data: Dict[str, Any], path: str) -> Any:
    if not path:
        return None
    cur: Any = data
    for part in path.split("."):
        if cur is None:
            return None
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            return None
    return cur


def build_template_context(
    message: str,
    session_id: str,
    facts: Dict[str, Any],
    vars: Dict[str, Any],
    disclaimer: str,
) -> Dict[str, Any]:
    ctx: Dict[str, Any] = {
        "message": message,
        "session_id": session_id,
        "disclaimer": disclaimer or DEFAULT_DISCLAIMER,
        "facts": facts,
    }
    ctx.update(vars)
    ctx.update(facts)
    return ctx


def resolve_template(text: str, ctx: Dict[str, Any]) -> str:
    if not text:
        return ""

    def replacer(match: re.Match[str]) -> str:
        key = match.group(1).strip()
        val = get_path(ctx, key)
        if val is None:
            return ""
        if isinstance(val, float):
            return f"{val:.2f}"
        return str(val)

    return re.sub(r"\{([^}]+)\}", replacer, text)


def is_truthy(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (list, dict, str)):
        return len(value) > 0
    if isinstance(value, (int, float)):
        return value != 0
    return True


def eval_when(expr: str, ctx: Dict[str, Any]) -> bool:
    expr = (expr or "").strip()
    if not expr:
        return False
    if expr.startswith("!"):
        return not eval_when(expr[1:].strip(), ctx)
    if expr in ("true", "True", "yes"):
        return True
    if expr in ("false", "False", "no"):
        return False
    val = get_path(ctx, expr)
    return is_truthy(val)


def coerce_arg_value(value: Any) -> Any:
    if isinstance(value, str):
        if value.isdigit():
            return int(value)
        try:
            if "." in value:
                return float(value)
        except ValueError:
            pass
    return value
