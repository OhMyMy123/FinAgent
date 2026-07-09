"""V4.4 — 审计上下文（request_id / user / session）"""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass
from typing import Optional

from app.user_auth.models import CurrentUser


@dataclass
class AuditContext:
    request_id: Optional[str] = None
    session_id: Optional[str] = None
    scene: Optional[str] = None
    user: Optional[CurrentUser] = None


_audit_context: ContextVar[Optional[AuditContext]] = ContextVar("finagent_audit_ctx", default=None)


def set_audit_context(
    *,
    request_id: Optional[str] = None,
    session_id: Optional[str] = None,
    scene: Optional[str] = None,
    user: Optional[CurrentUser] = None,
) -> None:
    _audit_context.set(
        AuditContext(
            request_id=request_id,
            session_id=session_id,
            scene=scene,
            user=user,
        )
    )


def get_audit_context() -> Optional[AuditContext]:
    return _audit_context.get()


def clear_audit_context() -> None:
    _audit_context.set(None)
