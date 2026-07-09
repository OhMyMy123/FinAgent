"""V4.5 — HITL 请求上下文（session / scene）"""

from __future__ import annotations

from contextvars import ContextVar
from typing import Optional

_hitl_session_id: ContextVar[Optional[str]] = ContextVar("finagent_hitl_session", default=None)
_hitl_scene: ContextVar[Optional[str]] = ContextVar("finagent_hitl_scene", default=None)


def set_hitl_context(*, session_id: Optional[str] = None, scene: Optional[str] = None) -> None:
    _hitl_session_id.set(session_id)
    _hitl_scene.set(scene)


def get_hitl_session_id() -> Optional[str]:
    return _hitl_session_id.get()


def get_hitl_scene() -> Optional[str]:
    return _hitl_scene.get()


def clear_hitl_context() -> None:
    _hitl_session_id.set(None)
    _hitl_scene.set(None)
