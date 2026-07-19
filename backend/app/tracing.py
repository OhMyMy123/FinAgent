"""V5.4 — Langfuse LangChain callbacks + run config (session/user/trace)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from app.config import settings
from app.observability.client import langfuse_enabled, reset_langfuse_client
from app.observability.context import ascii_safe_id, get_observability_context


# Kept for settings_admin hot-reload compatibility
def _reset_handler_cache() -> None:
    reset_langfuse_client()


def get_langchain_callbacks(session_id: str, scene: str = "credit_card") -> List[Any]:
    """
    Per-call CallbackHandler linked to the current request trace when available.
    Do not cache handlers across requests — each needs the correct trace_context.
    """
    if not langfuse_enabled():
        return []
    try:
        from langfuse.langchain import CallbackHandler

        obs = get_observability_context()
        trace_context = None
        if obs and obs.trace_id:
            trace_context = {"trace_id": obs.trace_id}
        handler = CallbackHandler(
            public_key=settings.langfuse_public_key.strip() or None,
            trace_context=trace_context,
        )
        # Touch unused args so call sites stay stable; attributes flow via metadata.
        _ = (session_id, scene)
        return [handler]
    except Exception:
        return []


def langfuse_run_metadata(session_id: str, scene: str = "credit_card") -> Dict[str, Any]:
    """Metadata keys consumed by Langfuse CallbackHandler for Sessions/Users."""
    obs = get_observability_context()
    session = ascii_safe_id(session_id, prefix="sess_")
    user = None
    if obs and obs.user_id:
        user = ascii_safe_id(obs.user_id, prefix="user_")
    meta: Dict[str, Any] = {
        "langfuse_tags": ["finagent", scene],
        "langfuse_trace_name": f"finagent-{scene}",
        "scene": scene,
    }
    if session:
        meta["langfuse_session_id"] = session
    if user:
        meta["langfuse_user_id"] = user
    if obs and obs.request_id:
        meta["request_id"] = obs.request_id
    return meta


def build_run_config(
    session_id: str,
    scene: str = "credit_card",
    *,
    thread_id: Optional[str] = None,
) -> Dict[str, Any]:
    """LangChain/LangGraph runnable config with Langfuse callbacks + session/user."""
    return {
        "configurable": {"thread_id": thread_id or session_id},
        "callbacks": get_langchain_callbacks(session_id, scene),
        "metadata": langfuse_run_metadata(session_id, scene),
    }
