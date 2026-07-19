"""V5.3 MCP catalog / gateway tests."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.mcp import (
    MCP_TOOL_WHITELIST,
    call_mcp_tool,
    list_mcp_tools,
    mcp_tool_count,
)


def test_list_mcp_tools_whitelist():
    items = list_mcp_tools()
    names = {i["name"] for i in items}
    assert names == set(MCP_TOOL_WHITELIST)
    assert mcp_tool_count() == len(MCP_TOOL_WHITELIST)
    for item in items:
        assert item["via"] == "invoke_tool"
        assert "inputSchema" in item


def test_call_mcp_tool_bill_summary():
    result = call_mcp_tool("get_bill_summary", {"month": "2026-05"})
    assert "error" not in result or "total_amount" in result
    assert result.get("month") == "2026-05" or "total_amount" in result
    assert "total_amount" in result


def test_call_mcp_tool_teller_rag():
    result = call_mcp_tool("search_teller_knowledge", {"query": "大额取款", "top_k": 2})
    assert result.get("code") != "mcp_tool_not_allowed"
    assert isinstance(result, dict)


def test_call_mcp_rejects_non_whitelist():
    result = call_mcp_tool("create_service_ticket", {"title": "x"})
    assert result.get("code") == "mcp_tool_not_allowed"


def test_health_and_mcp_api():
    with TestClient(app) as client:
        h = client.get("/api/health")
        assert h.status_code == 200
        data = h.json()
        assert data["version"] == "5.7.0"
        assert data["mcp_server_ready"] is True
        assert data["mcp_tool_count"] == len(MCP_TOOL_WHITELIST)

        r = client.get("/api/mcp/tools")
        assert r.status_code == 200
        body = r.json()
        assert body["count"] == len(MCP_TOOL_WHITELIST)
        assert body["transport"] == "stdio"
        assert any(i["name"] == "get_bill_summary" for i in body["items"])


def test_fastmcp_server_module():
    from app.mcp.server import mcp, run_stdio_server

    assert mcp is not None
    assert callable(run_stdio_server)
