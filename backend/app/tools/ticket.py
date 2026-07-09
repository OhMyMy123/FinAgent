"""V3.3 — 客服工单创建 Tool（本地 Mock 或 Java HTTP）"""

from __future__ import annotations

import uuid
from typing import Any, Dict

import app.config as config_mod
from app.tools.access_gate import require_tool_access


def _local_create_service_ticket(
    ticket_type: str,
    title: str,
    payload: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    ticket_id = f"WO-{uuid.uuid4().hex[:8].upper()}"
    return {
        "ticket_id": ticket_id,
        "ticket_type": ticket_type,
        "title": title,
        "status": "submitted",
        "sla_hours": 24,
        "payload": payload or {},
        "message": f"工单 {ticket_id} 已提交，预计 1 个工作日内处理。",
    }


def create_service_ticket(
    ticket_type: str,
    title: str,
    payload: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """创建后台处理工单（Mock / Java HTTP）。"""
    denied = require_tool_access("create_service_ticket")
    if denied:
        return denied
    if config_mod.settings.java_tools_enabled:
        from app.tools.bill_client import fetch_create_ticket

        result = fetch_create_ticket(ticket_type, title, payload)
    else:
        result = _local_create_service_ticket(ticket_type, title, payload)
    from app.audit.recorder import record_tool_invoke

    record_tool_invoke(
        "create_service_ticket",
        {"ticket_type": ticket_type, "title": title},
    )
    return result
