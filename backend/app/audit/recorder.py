"""V4.4 — 审计事件记录 API"""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import app.config as config_mod
from app.audit.context import get_audit_context
from app.audit.store import append_event, configure_audit_db, get_audit_db_path, query_events, reset_audit_db, _init_db
from app.user_auth.models import CurrentUser

_SENSITIVE_PATTERN = re.compile(
    r"(验证码|cvv|密码|卡号|\d{6,})",
    re.IGNORECASE,
)


def audit_enabled() -> bool:
    return bool(getattr(config_mod.settings, "audit_enabled", True))


def reset_audit_store(path: str | None = None) -> None:
    reset_audit_db(path)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _preview_message(message: str, limit: int = 120) -> str:
    text = (message or "").strip().replace("\n", " ")
    if _SENSITIVE_PATTERN.search(text):
        return "[redacted:sensitive]"
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def _user_fields(user: Optional[CurrentUser]) -> Dict[str, Optional[str]]:
    if user is None:
        return {
            "user_id": None,
            "username": None,
            "role": None,
        }
    return {
        "user_id": user.user_id,
        "username": user.username,
        "role": user.role,
    }


def record_audit(
    event_type: str,
    outcome: str,
    *,
    user: Optional[CurrentUser] = None,
    request_id: Optional[str] = None,
    session_id: Optional[str] = None,
    scene: Optional[str] = None,
    resolved_scene: Optional[str] = None,
    tool_name: Optional[str] = None,
    message_preview: Optional[str] = None,
    detail: Optional[Dict[str, Any]] = None,
) -> None:
    if not audit_enabled():
        return
    ctx = get_audit_context()
    if user is None and ctx and ctx.user:
        user = ctx.user
    if request_id is None and ctx:
        request_id = ctx.request_id
    if session_id is None and ctx:
        session_id = ctx.session_id
    if scene is None and ctx:
        scene = ctx.scene

    event = {
        "event_id": str(uuid.uuid4()),
        "timestamp": _now_iso(),
        "event_type": event_type,
        "outcome": outcome,
        "request_id": request_id,
        "session_id": session_id,
        "scene": scene,
        "resolved_scene": resolved_scene,
        "tool_name": tool_name,
        "message_preview": message_preview,
        "detail": detail or {},
        **_user_fields(user),
    }
    append_event(event)


def record_auth_login(user: Optional[CurrentUser], *, success: bool, username: str = "") -> None:
    record_audit(
        "auth.login",
        "success" if success else "denied",
        user=user,
        message_preview=username[:64] if username else None,
        detail={"username": username[:64] if username else None},
    )


def record_chat_request(
    user: CurrentUser,
    message: str,
    scene: str,
    request_id: str,
    session_id: Optional[str],
) -> None:
    record_audit(
        "chat.request",
        "success",
        user=user,
        request_id=request_id,
        session_id=session_id,
        scene=scene,
        message_preview=_preview_message(message),
    )


def record_chat_response(user: CurrentUser, payload: Dict[str, Any], request_id: str) -> None:
    record_audit(
        "chat.response",
        "success" if payload.get("guard_passed", True) else "corrected",
        user=user,
        request_id=request_id,
        session_id=payload.get("session_id"),
        scene=payload.get("scene"),
        resolved_scene=payload.get("scene"),
        detail={
            "mode": payload.get("mode"),
            "guard_passed": payload.get("guard_passed", True),
            "handoff": payload.get("handoff", False),
            "tools_used": payload.get("tools_used") or [],
            "workflow_id": payload.get("workflow_id"),
        },
    )


def record_acl_scene_denied(user: CurrentUser, scene_id: str, message: str = "") -> None:
    record_audit(
        "acl.scene_denied",
        "denied",
        user=user,
        scene=scene_id,
        resolved_scene=scene_id,
        message_preview=_preview_message(message) if message else None,
        detail={"scene": scene_id},
    )


def record_acl_session_denied(user: CurrentUser, session_id: str) -> None:
    record_audit(
        "acl.session_denied",
        "denied",
        user=user,
        session_id=session_id,
        detail={"session_id": session_id},
    )


def record_tool_denied(tool_name: str, user: Optional[CurrentUser] = None, detail: Optional[Dict] = None) -> None:
    record_audit(
        "acl.tool_denied",
        "denied",
        user=user,
        tool_name=tool_name,
        detail=detail or {},
    )


def record_tool_invoke(tool_name: str, args: Optional[Dict[str, Any]] = None) -> None:
    safe_args = {}
    if args:
        for key, value in args.items():
            if key in ("password", "cvv", "token"):
                safe_args[key] = "[redacted]"
            else:
                safe_args[key] = value
    record_audit(
        "tool.invoke",
        "success",
        tool_name=tool_name,
        detail={"args": safe_args},
    )


def record_hitl_proposed(
    tool_name: str,
    confirmation_id: str,
    args: Optional[Dict[str, Any]] = None,
    *,
    session_id: Optional[str] = None,
) -> None:
    record_audit(
        "hitl.proposed",
        "pending",
        tool_name=tool_name,
        session_id=session_id,
        detail={"confirmation_id": confirmation_id, "args": args or {}},
    )


def record_hitl_confirmed(
    tool_name: str,
    confirmation_id: str,
    args: Optional[Dict[str, Any]] = None,
    *,
    session_id: Optional[str] = None,
    user: Optional[CurrentUser] = None,
) -> None:
    record_audit(
        "hitl.confirmed",
        "success",
        user=user,
        tool_name=tool_name,
        session_id=session_id,
        detail={"confirmation_id": confirmation_id, "args": args or {}},
    )


def record_hitl_rejected(
    tool_name: str,
    confirmation_id: str,
    *,
    session_id: Optional[str] = None,
    user: Optional[CurrentUser] = None,
) -> None:
    record_audit(
        "hitl.rejected",
        "denied",
        user=user,
        tool_name=tool_name,
        session_id=session_id,
        detail={"confirmation_id": confirmation_id},
    )


def record_handoff_ticket(
    session_id: str,
    ticket_id: str,
    message_preview: str = "",
) -> None:
    record_audit(
        "guard.handoff_ticket",
        "success",
        session_id=session_id,
        message_preview=message_preview[:120] if message_preview else None,
        detail={"ticket_id": ticket_id},
    )


def list_audit_events(
    *,
    user_id: Optional[str] = None,
    session_id: Optional[str] = None,
    request_id: Optional[str] = None,
    event_type: Optional[str] = None,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    return query_events(
        user_id=user_id,
        session_id=session_id,
        request_id=request_id,
        event_type=event_type,
        limit=limit,
    )


def init_audit_from_settings() -> None:
    path = getattr(config_mod.settings, "audit_db_path", "") or None
    configure_audit_db(path)
    db_path = get_audit_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if not db_path.exists():
        _init_db(db_path)
