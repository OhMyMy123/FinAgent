"""V2.2/V3.5 — YAML 场景与工作流 Tool 实现注册"""

from typing import Any, Callable, Dict

from app.tools.bill import get_bill_summary, list_transactions
from app.tools.card_rules import query_card_rules
from app.tools.installment import calculate_installment
from app.tools.ticket import create_service_ticket
from app.tools.kbase import search_teller_knowledge
from app.tools.wealth import search_wealth_products

ToolFn = Callable[..., Dict[str, Any]]

TOOL_REGISTRY: Dict[str, ToolFn] = {
    "search_wealth_products": search_wealth_products,
    "search_teller_knowledge": search_teller_knowledge,
    "get_bill_summary": get_bill_summary,
    "list_transactions": list_transactions,
    "calculate_installment": calculate_installment,
    "query_card_rules": query_card_rules,
    "create_service_ticket": create_service_ticket,
}


def get_tool(name: str) -> ToolFn:
    if name not in TOOL_REGISTRY:
        raise KeyError(f"未注册的 Tool 实现: {name}")
    return TOOL_REGISTRY[name]


def invoke_tool(name: str, args: Dict[str, Any], *, skip_hitl: bool = False) -> Dict[str, Any]:
    from app.observability import observe_span, update_span_output

    with observe_span(
        f"tool.{name}",
        as_type="tool",
        input={"name": name, "args": args},
        metadata={"tool_name": name, "skip_hitl": skip_hitl},
    ) as obs:
        if not skip_hitl:
            from app.hitl.gate import intercept_tool_invoke

            blocked = intercept_tool_invoke(name, args)
            if blocked:
                update_span_output(obs, {"blocked": True, "result": blocked}, level="WARNING")
                return blocked
        fn = get_tool(name)
        result = fn(**{k: v for k, v in args.items() if v is not None and v != ""})
        # Avoid dumping huge payloads into traces
        preview = result if not isinstance(result, dict) else {
            k: result[k]
            for k in list(result.keys())[:12]
        }
        update_span_output(obs, {"ok": True, "keys": list(result.keys()) if isinstance(result, dict) else type(result).__name__, "preview": preview})
        return result
