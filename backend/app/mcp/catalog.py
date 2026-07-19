"""V5.3 — MCP Tool catalog (whitelist + invoke_tool gateway)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from app.tools.registry import TOOL_REGISTRY, invoke_tool
from app.user_auth.models import CurrentUser
from app.user_auth.tool_context import clear_current_tool_user, set_current_tool_user

# Demo-safe tools (avoid HITL-heavy create_service_ticket / high-amount installment by default)
MCP_TOOL_WHITELIST: tuple[str, ...] = (
    "search_teller_knowledge",
    "get_bill_summary",
    "list_transactions",
    "query_card_rules",
    "search_wealth_products",
)


@dataclass(frozen=True)
class McpToolSpec:
    name: str
    description: str
    # JSON Schema fragment for documentation / low-level clients
    input_schema: Dict[str, Any]


TOOL_SPECS: Dict[str, McpToolSpec] = {
    "search_teller_knowledge": McpToolSpec(
        name="search_teller_knowledge",
        description="Search teller / regulatory knowledge base (RAG).",
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query"},
                "top_k": {"type": "integer", "description": "Top K results", "default": 3},
            },
            "required": ["query"],
        },
    ),
    "get_bill_summary": McpToolSpec(
        name="get_bill_summary",
        description="Get credit card bill summary for a month (YYYY-MM).",
        input_schema={
            "type": "object",
            "properties": {
                "month": {"type": "string", "description": "Bill month YYYY-MM"},
            },
            "required": ["month"],
        },
    ),
    "list_transactions": McpToolSpec(
        name="list_transactions",
        description="List credit card transactions for a month.",
        input_schema={
            "type": "object",
            "properties": {
                "month": {"type": "string", "description": "Month YYYY-MM"},
                "min_amount": {"type": "number", "default": 0},
                "limit": {"type": "integer", "default": 10},
                "merchant_keyword": {"type": "string", "default": ""},
            },
            "required": ["month"],
        },
    ),
    "query_card_rules": McpToolSpec(
        name="query_card_rules",
        description="Query credit card business rules (due_date_change / installment).",
        input_schema={
            "type": "object",
            "properties": {
                "rule_type": {
                    "type": "string",
                    "description": "due_date_change or installment",
                    "default": "due_date_change",
                },
            },
            "required": [],
        },
    ),
    "search_wealth_products": McpToolSpec(
        name="search_wealth_products",
        description="Search wealth products by keyword / risk preference.",
        input_schema={
            "type": "object",
            "properties": {
                "query": {"type": "string", "default": ""},
                "risk_level": {"type": "string", "default": ""},
            },
            "required": [],
        },
    ),
}


def mcp_service_user(role: str = "admin") -> CurrentUser:
    """Service principal for MCP calls (enables ACL + audit when JWT mode is on)."""
    return CurrentUser(
        user_id="mcp_service",
        username="mcp",
        role=role,
        display_name="MCP Service",
        auth_method="mcp",
    )


def list_mcp_tools() -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for name in MCP_TOOL_WHITELIST:
        if name not in TOOL_REGISTRY:
            continue
        spec = TOOL_SPECS.get(name)
        items.append(
            {
                "name": name,
                "description": spec.description if spec else f"FinAgent tool {name}",
                "inputSchema": spec.input_schema if spec else {"type": "object", "properties": {}},
                "via": "invoke_tool",
            }
        )
    return items


def mcp_tool_count() -> int:
    return len(list_mcp_tools())


def call_mcp_tool(
    name: str,
    arguments: Optional[Dict[str, Any]] = None,
    *,
    role: str = "admin",
    skip_hitl: bool = False,
) -> Dict[str, Any]:
    """
    Call a whitelisted FinAgent tool through invoke_tool (ACL/HITL/audit preserved).
    """
    args = dict(arguments or {})
    if name not in MCP_TOOL_WHITELIST:
        return {
            "error": f"Tool {name!r} is not exposed via MCP whitelist",
            "code": "mcp_tool_not_allowed",
            "allowed": list(MCP_TOOL_WHITELIST),
        }
    if name not in TOOL_REGISTRY:
        return {"error": f"Unknown tool {name!r}", "code": "mcp_tool_unknown"}

    set_current_tool_user(mcp_service_user(role=role))
    try:
        result = invoke_tool(name, args, skip_hitl=skip_hitl)
        if not isinstance(result, dict):
            return {"result": result}
        return result
    finally:
        clear_current_tool_user()


def call_mcp_tool_text(name: str, arguments: Optional[Dict[str, Any]] = None, **kwargs: Any) -> str:
    """JSON string helper for FastMCP tool return values."""
    return json.dumps(call_mcp_tool(name, arguments, **kwargs), ensure_ascii=False, indent=2)
