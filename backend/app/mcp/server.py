"""V5.3 — FinAgent MCP Server (stdio) via FastMCP + invoke_tool gateway."""

from __future__ import annotations

from typing import Optional

from mcp.server.fastmcp import FastMCP

from app.mcp.catalog import call_mcp_tool_text

mcp = FastMCP(
    "finagent",
    instructions=(
        "FinAgent financial tools MCP server. "
        "All tools go through invoke_tool (ACL / HITL / audit). "
        "Use for teller RAG, bill summary, transactions, card rules, wealth search."
    ),
)


@mcp.tool(name="search_teller_knowledge")
def search_teller_knowledge(query: str, top_k: int = 3) -> str:
    """Search teller / regulatory knowledge base (RAG)."""
    return call_mcp_tool_text(
        "search_teller_knowledge",
        {"query": query, "top_k": top_k},
    )


@mcp.tool(name="get_bill_summary")
def get_bill_summary(month: str) -> str:
    """Get credit card bill summary for month YYYY-MM."""
    return call_mcp_tool_text("get_bill_summary", {"month": month})


@mcp.tool(name="list_transactions")
def list_transactions(
    month: str,
    min_amount: float = 0,
    limit: int = 10,
    merchant_keyword: str = "",
) -> str:
    """List credit card transactions for a month."""
    return call_mcp_tool_text(
        "list_transactions",
        {
            "month": month,
            "min_amount": min_amount,
            "limit": limit,
            "merchant_keyword": merchant_keyword,
        },
    )


@mcp.tool(name="query_card_rules")
def query_card_rules(rule_type: str = "due_date_change") -> str:
    """Query credit card business rules (due_date_change / installment)."""
    return call_mcp_tool_text("query_card_rules", {"rule_type": rule_type})


@mcp.tool(name="search_wealth_products")
def search_wealth_products(query: str = "", risk_level: str = "") -> str:
    """Search wealth products by keyword / risk preference."""
    return call_mcp_tool_text(
        "search_wealth_products",
        {"query": query, "risk_level": risk_level},
    )


def run_stdio_server() -> None:
    """Entry: MCP stdio transport for Cursor / Claude Desktop."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    run_stdio_server()
