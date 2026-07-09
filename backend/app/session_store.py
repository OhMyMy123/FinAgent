"""V0.5/V1 Harness — 会话记忆（Memory）

内存存储 + 可选 Redis 持久化（REDIS_URL）。
V2.5 — 会话元数据（列表/详情 API）。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from langchain_core.messages import BaseMessage

from app.checkpoint import delete_session as redis_delete
from app.checkpoint import load_messages as redis_load
from app.checkpoint import save_messages as redis_save

_sessions: Dict[str, List[BaseMessage]] = {}
_last_month: Dict[str, str] = {}
_session_meta: Dict[str, Dict[str, Any]] = {}

MAX_MESSAGES = 30


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _message_role(msg: BaseMessage) -> str:
    role = getattr(msg, "type", "unknown")
    if role == "human":
        return "user"
    if role == "ai":
        return "assistant"
    return str(role)


def _message_content(msg: BaseMessage) -> str:
    content = getattr(msg, "content", "")
    if isinstance(content, str):
        return content
    return str(content)


def get_history(session_id: str) -> List[BaseMessage]:
    redis_msgs = redis_load(session_id)
    if redis_msgs is not None:
        _sessions[session_id] = list(redis_msgs)
        return list(redis_msgs)
    return list(_sessions.get(session_id, []))


def save_history(session_id: str, messages: List[BaseMessage]) -> None:
    trimmed = list(messages[-MAX_MESSAGES:])
    _sessions[session_id] = trimmed
    redis_save(session_id, trimmed, MAX_MESSAGES)
    touch_session(session_id, message_count=len(trimmed))


def append_turn_history(session_id: str, user_message: str, assistant_reply: str) -> None:
    from langchain_core.messages import AIMessage, HumanMessage

    history = get_history(session_id)
    save_history(
        session_id,
        history + [HumanMessage(content=user_message), AIMessage(content=assistant_reply)],
    )


def touch_session(
    session_id: str,
    *,
    scene: Optional[str] = None,
    message_count: Optional[int] = None,
    user_id: Optional[str] = None,
) -> None:
    now = _now_iso()
    meta = _session_meta.setdefault(
        session_id,
        {"created_at": now, "updated_at": now, "message_count": 0, "last_scene": None, "user_id": None},
    )
    if meta.get("created_at") is None:
        meta["created_at"] = now
    meta["updated_at"] = now
    if scene:
        meta["last_scene"] = scene
    if user_id:
        meta["user_id"] = user_id
    if message_count is not None:
        meta["message_count"] = message_count
    elif session_id in _sessions:
        meta["message_count"] = len(_sessions[session_id])


def get_session_user_id(session_id: str) -> Optional[str]:
    meta = _session_meta.get(session_id)
    if meta:
        return meta.get("user_id")
    return None


def user_can_access_session(session_id: str, user_id: str, *, is_admin: bool = False) -> bool:
    owner = get_session_user_id(session_id)
    if owner is None:
        return True
    if is_admin:
        return True
    return owner == user_id


def list_sessions(user_id: Optional[str] = None, *, is_admin: bool = False) -> List[Dict[str, Any]]:
    ids = set(_sessions.keys()) | set(_session_meta.keys())
    summaries: List[Dict[str, Any]] = []
    for sid in sorted(ids):
        meta = _session_meta.get(sid, {})
        owner = meta.get("user_id")
        if user_id and not is_admin:
            if owner is not None and owner != user_id:
                continue
        summaries.append(
            {
                "session_id": sid,
                "message_count": meta.get("message_count", len(_sessions.get(sid, []))),
                "last_scene": meta.get("last_scene"),
                "created_at": meta.get("created_at"),
                "updated_at": meta.get("updated_at"),
                "user_id": owner,
            }
        )
    return summaries


def get_session_detail(
    session_id: str,
    *,
    user_id: Optional[str] = None,
    is_admin: bool = False,
) -> Optional[Dict[str, Any]]:
    if not session_exists(session_id):
        return None
    if user_id and not user_can_access_session(session_id, user_id, is_admin=is_admin):
        return None

    messages = get_history(session_id)
    meta = _session_meta.get(session_id, {})
    return {
        "session_id": session_id,
        "message_count": len(messages) if messages else int(meta.get("message_count") or 0),
        "last_scene": meta.get("last_scene"),
        "created_at": meta.get("created_at"),
        "updated_at": meta.get("updated_at"),
        "user_id": meta.get("user_id"),
        "messages": [
            {"role": _message_role(m), "content": _message_content(m)}
            for m in messages
        ],
    }


def clear_session(session_id: str) -> None:
    _sessions.pop(session_id, None)
    _last_month.pop(session_id, None)
    _session_meta.pop(session_id, None)
    redis_delete(session_id)


def get_last_month(session_id: str) -> Optional[str]:
    return _last_month.get(session_id)


def set_last_month(session_id: str, month: str) -> None:
    if month:
        _last_month[session_id] = month


def session_exists(session_id: str) -> bool:
    if session_id in _sessions or session_id in _session_meta:
        return True
    return redis_load(session_id) is not None
