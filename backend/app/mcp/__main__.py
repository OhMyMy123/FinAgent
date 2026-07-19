"""V5.3 — Run FinAgent MCP Server over stdio.

Usage (from backend/):
  python -m app.mcp
  python scripts/run_mcp_server.py

Cursor mcp.json example: see repo mcp.json.example
"""

from app.mcp.server import run_stdio_server

if __name__ == "__main__":
    run_stdio_server()
