"""CLI entry for FinAgent MCP stdio server (V5.3)."""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure backend/ is on sys.path when launched as scripts/run_mcp_server.py
_BACKEND = Path(__file__).resolve().parents[1]
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from app.mcp.server import run_stdio_server


def main() -> None:
    run_stdio_server()


if __name__ == "__main__":
    main()
