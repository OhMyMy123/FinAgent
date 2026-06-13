"""FinAgent 入口 — 委托 V1 LangGraph 编排器"""

from typing import Any, Dict, Optional

from app.orchestrator import aiter_agent_stream, run_orchestrator
from app.scene_registry import resolve_scene

# 兼容旧 import
run_agent = run_orchestrator

__all__ = [
    "run_agent",
    "run_orchestrator",
    "aiter_agent_stream",
    "resolve_scene",
]
