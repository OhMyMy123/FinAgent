"""V4.5 — 待确认操作内存存储"""

from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


@dataclass
class PendingAction:
    confirmation_id: str
    session_id: str
    tool_name: str
    args: Dict[str, Any]
    scene: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    user_id: Optional[str] = None
    message: str = ""


_lock = threading.Lock()
_pending: Dict[str, PendingAction] = {}


def clear_pending_store() -> None:
    with _lock:
        _pending.clear()


def create_pending(
    *,
    session_id: str,
    tool_name: str,
    args: Dict[str, Any],
    scene: str = "",
    user_id: Optional[str] = None,
    message: str = "",
) -> PendingAction:
    confirmation_id = str(uuid.uuid4())
    action = PendingAction(
        confirmation_id=confirmation_id,
        session_id=session_id,
        tool_name=tool_name,
        args=dict(args),
        scene=scene,
        user_id=user_id,
        message=message,
    )
    with _lock:
        _pending[confirmation_id] = action
    return action


def get_pending(confirmation_id: str) -> Optional[PendingAction]:
    with _lock:
        return _pending.get(confirmation_id)


def pop_pending(confirmation_id: str) -> Optional[PendingAction]:
    with _lock:
        return _pending.pop(confirmation_id, None)


def list_pending_for_session(session_id: str) -> List[PendingAction]:
    with _lock:
        return [p for p in _pending.values() if p.session_id == session_id]
