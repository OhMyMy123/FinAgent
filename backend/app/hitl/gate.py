"""V4.5 — Tool 调用 HITL 拦截"""

from __future__ import annotations

from typing import Any, Dict, Optional

from app.hitl.context import get_hitl_scene, get_hitl_session_id
from app.hitl.rules import hitl_enabled, load_hitl_rules
from app.hitl.store import create_pending
from app.user_auth.tool_context import get_current_tool_user


def is_hitl_pending(data: Any) -> bool:
    return isinstance(data, dict) and data.get("code") == "hitl_pending"


def requires_confirmation(tool_name: str, args: Dict[str, Any]) -> bool:
    rules = load_hitl_rules()
    if tool_name in rules.confirm_tools:
        return True
    threshold = rules.confirm_with_threshold.get(tool_name)
    if not threshold:
        return False
    field = str(threshold.get("field", "amount"))
    try:
        gte = float(threshold.get("gte", 0))
        value = float(args.get(field, 0) or 0)
    except (TypeError, ValueError):
        return False
    return value >= gte


def build_confirm_message(tool_name: str, args: Dict[str, Any]) -> str:
    rules = load_hitl_rules()
    if tool_name == "create_service_ticket":
        title = str(args.get("title") or args.get("ticket_type") or "后台工单")
        return f"即将创建工单：{title}"
    if tool_name == "calculate_installment":
        amount = args.get("amount", "?")
        periods = args.get("periods", "?")
        return f"即将提交分期申请：金额 {amount} 元，{periods} 期"
    return f"即将执行操作 {tool_name}，参数 {args}"


def pending_action_payload(action) -> Dict[str, Any]:
    return {
        "confirmation_id": action.confirmation_id,
        "tool_name": action.tool_name,
        "args": action.args,
        "message": action.message,
        "scene": action.scene,
    }


def intercept_tool_invoke(tool_name: str, args: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not hitl_enabled() or not requires_confirmation(tool_name, args):
        return None

    session_id = get_hitl_session_id() or ""
    scene = get_hitl_scene() or ""
    user = get_current_tool_user()
    message = build_confirm_message(tool_name, args)
    prompt = load_hitl_rules().confirm_prompt
    full_message = f"{message}\n\n{prompt}" if prompt else message

    action = create_pending(
        session_id=session_id,
        tool_name=tool_name,
        args=args,
        scene=scene,
        user_id=user.user_id if user else None,
        message=full_message,
    )

    from app.audit.recorder import record_hitl_proposed

    record_hitl_proposed(action.tool_name, action.confirmation_id, action.args, session_id=session_id)

    return {
        "code": "hitl_pending",
        "confirmation_id": action.confirmation_id,
        "tool": tool_name,
        "args": args,
        "message": full_message,
        "pending_action": pending_action_payload(action),
    }
