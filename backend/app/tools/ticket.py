"""V3.3 — 客服工单创建 Tool（本地 Mock 或 Java HTTP）"""

from __future__ import annotations

import uuid
from typing import Any, Dict

import app.config as config_mod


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
    if config_mod.settings.java_tools_enabled:
        from app.tools.bill_client import fetch_create_ticket

        return fetch_create_ticket(ticket_type, title, payload)
    return _local_create_service_ticket(ticket_type, title, payload)
