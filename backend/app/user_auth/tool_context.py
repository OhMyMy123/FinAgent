"""V4.3 — 请求级 Tool ACL 上下文（ContextVar）"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Optional

from app.user_auth.models import CurrentUser

_current_tool_user: ContextVar[Optional[CurrentUser]] = ContextVar("finagent_tool_user", default=None)


def set_current_tool_user(user: Optional[CurrentUser]) -> None:
    _current_tool_user.set(user)


def get_current_tool_user() -> Optional[CurrentUser]:
    return _current_tool_user.get()


def clear_current_tool_user() -> None:
    _current_tool_user.set(None)
