"""V4.5 — 转人工自动建工单"""

from __future__ import annotations

from typing import Any, Dict

from app.hitl.rules import load_hitl_rules
from app.tools.registry import invoke_tool


def enrich_handoff_response(
    result: Dict[str, Any],
    user_message: str,
    session_id: str,
) -> Dict[str, Any]:
    rules = load_hitl_rules().handoff
    if not rules.auto_ticket:
        return result

    preview = (user_message or "").strip().replace("\n", " ")[:80]
    title = rules.title_template.format(preview=preview or "用户请求")
    ticket = invoke_tool(
        "create_service_ticket",
        {
            "ticket_type": rules.ticket_type,
            "title": title,
            "payload": {"session_id": session_id, "source": "handoff_guard"},
        },
        skip_hitl=True,
    )
    if ticket.get("code") == "tool_forbidden":
        result["handoff_ticket_error"] = ticket.get("error")
        return result

    ticket_id = ticket.get("ticket_id", "")
    from app.audit.recorder import record_handoff_ticket

    record_handoff_ticket(session_id, ticket_id, preview)

    reply = result.get("reply", "")
    if ticket_id:
        suffix = f"\n\n已为您登记转人工工单 {ticket_id}，客服将尽快处理。"
        if ticket_id not in reply:
            result["reply"] = reply.rstrip() + suffix
    result["handoff_ticket_id"] = ticket_id
    return result
