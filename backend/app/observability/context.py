"""V5.4 — Request-scoped Langfuse context (session / user / request_id)."""

from __future__ import annotations

import hashlib
import logging
import re
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Iterator, Optional

from app.observability.client import create_trace_id, flush_langfuse, get_langfuse_client, langfuse_enabled

logger = logging.getLogger(__name__)

_ASCII_RE = re.compile(r"^[\x20-\x7E]+$")


@dataclass
class ObservabilityContext:
    request_id: Optional[str] = None
    session_id: Optional[str] = None
    user_id: Optional[str] = None
    scene: Optional[str] = None
    trace_id: Optional[str] = None


_obs_context: ContextVar[Optional[ObservabilityContext]] = ContextVar(
    "finagent_obs_ctx", default=None
)


def get_observability_context() -> Optional[ObservabilityContext]:
    return _obs_context.get()


def set_observability_context(ctx: Optional[ObservabilityContext]) -> None:
    _obs_context.set(ctx)


def clear_observability_context() -> None:
    _obs_context.set(None)


def ascii_safe_id(value: Optional[str], *, prefix: str = "id_") -> Optional[str]:
    """Langfuse requires US-ASCII ≤200 for session_id / user_id."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if _ASCII_RE.match(text) and len(text) <= 200:
        return text
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]
    out = f"{prefix}{digest}"
    return out[:200]


@contextmanager
def trace_chat_request(
    *,
    request_id: str,
    session_id: Optional[str],
    scene: str,
    user_id: Optional[str] = None,
    username: Optional[str] = None,
) -> Iterator[Optional[ObservabilityContext]]:
    """
    Root observation for a chat turn.
    When Langfuse is disabled or setup fails, yields a local context only (no network).
    """
    safe_session = ascii_safe_id(session_id, prefix="sess_")
    safe_user = ascii_safe_id(user_id or username, prefix="user_")
    trace_id = create_trace_id(seed=request_id) if langfuse_enabled() else None
    ctx = ObservabilityContext(
        request_id=request_id,
        session_id=session_id,
        user_id=user_id or username,
        scene=scene,
        trace_id=trace_id,
    )
    token = _obs_context.set(ctx)
    client = get_langfuse_client()

    obs_cm: Any = nullcontext()
    prop_cm: Any = nullcontext()

    if client is not None and trace_id:
        meta = {
            "request_id": (request_id or "")[:200],
            "scene": (scene or "")[:200],
        }
        if username:
            meta["username"] = ascii_safe_id(username, prefix="uname_") or "user"
        try:
            from langfuse import propagate_attributes

            obs_cm = client.start_as_current_observation(
                name=f"finagent.chat.{scene}",
                as_type="agent",
                trace_context={"trace_id": trace_id},
                metadata=meta,
                input={"scene": scene, "session_id": safe_session},
            )
            prop_cm = propagate_attributes(
                user_id=safe_user,
                session_id=safe_session,
                metadata=meta,
                tags=["finagent", scene],
                trace_name=f"finagent-{scene}",
            )
        except Exception as exc:
            logger.warning("Langfuse trace setup failed, continuing without remote spans: %s", exc)
            obs_cm = nullcontext()
            prop_cm = nullcontext()

    try:
        with obs_cm:
            with prop_cm:
                yield ctx
    finally:
        _obs_context.reset(token)
        try:
            flush_langfuse()
        except Exception:
            pass
