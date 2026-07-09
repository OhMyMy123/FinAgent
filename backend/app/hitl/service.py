"""V4.5 — 确认 / 拒绝待执行操作"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from app.hitl.gate import build_confirm_message
from app.hitl.store import get_pending, pop_pending
from app.tools.registry import invoke_tool
from app.user_auth.models import CurrentUser


def _format_tool_result(tool_name: str, data: Dict[str, Any], scene: str) -> str:
    from app.guard_rules import get_scene_guard_rules

    disclaimer = get_scene_guard_rules(scene).required_disclaimer or "以上信息仅供参考。"
    if data.get("code") == "tool_forbidden":
        return f"{data.get('error', 'Tool 无权限')}\n\n{disclaimer}"
    if tool_name == "create_service_ticket" and data.get("ticket_id"):
        return (
            f"工单已创建：{data['ticket_id']}。\n{data.get('message', '')}\n\n{disclaimer}"
        )
    if tool_name == "calculate_installment" and "monthly_payment" in data:
        return (
            f"分期方案已确认：{data['periods']} 期，每期约 {data['monthly_payment']} 元，"
            f"总还款 {data.get('total_repay', '?')} 元。\n\n{disclaimer}"
        )
    summary = json.dumps(data, ensure_ascii=False)[:200]
    return f"操作已完成：{summary}\n\n{disclaimer}"


def resolve_confirmation(
    session_id: str,
    confirmation_id: str,
    approved: bool,
    user: Optional[CurrentUser] = None,
) -> Dict[str, Any]:
    pending = get_pending(confirmation_id)
    if pending is None:
        raise ValueError("confirmation_not_found")
    if pending.session_id != session_id:
        raise ValueError("confirmation_session_mismatch")

    from app.audit.recorder import record_hitl_confirmed, record_hitl_rejected
    from app.schemas import ToolCallRecord

    scene = pending.scene or "credit_card"
    pop_pending(confirmation_id)

    if not approved:
        record_hitl_rejected(pending.tool_name, confirmation_id, session_id=session_id, user=user)
        return {
            "session_id": session_id,
            "reply": "已取消该操作，如需帮助请继续提问或联系人工客服。",
            "tool_calls": [
                ToolCallRecord(
                    name=pending.tool_name,
                    args=pending.args,
                    result_summary="用户已取消确认",
                    pending=True,
                ).model_dump()
            ],
            "mode": "mock",
            "guard_passed": True,
            "guard_notes": "HITL 用户取消",
            "handoff": False,
            "scene": scene,
            "citations": [],
            "awaiting_confirmation": False,
        }

    data = invoke_tool(pending.tool_name, pending.args, skip_hitl=True)
    record_hitl_confirmed(pending.tool_name, confirmation_id, pending.args, session_id=session_id, user=user)

    denied = data.get("code") == "tool_forbidden"
    tool_call = ToolCallRecord(
        name=pending.tool_name,
        args=pending.args,
        result_summary=(
            str(data.get("error") or "Tool 无权限")
            if denied
            else build_confirm_message(pending.tool_name, pending.args).replace("即将", "已")
        ),
        denied=denied,
    )
    reply = _format_tool_result(pending.tool_name, data, scene)
    return {
        "session_id": session_id,
        "reply": reply,
        "tool_calls": [tool_call.model_dump()],
        "mode": "mock",
        "guard_passed": not denied,
        "guard_notes": "HITL 用户已确认执行" if not denied else "Tool ACL 拒绝",
        "handoff": False,
        "scene": scene,
        "citations": [],
        "awaiting_confirmation": False,
    }
