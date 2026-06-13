"""V1 — Langfuse 可观测（可选）"""

from typing import Any, List

from app.config import settings

_handler = None


def _get_handler():
    global _handler
    if _handler is not None:
        return _handler
    if not settings.langfuse_enabled:
        return None
    try:
        import os

        os.environ.setdefault("LANGFUSE_PUBLIC_KEY", settings.langfuse_public_key)
        os.environ.setdefault("LANGFUSE_SECRET_KEY", settings.langfuse_secret_key)
        os.environ.setdefault("LANGFUSE_HOST", settings.langfuse_host)
        from langfuse.langchain import CallbackHandler

        _handler = CallbackHandler(trace_name="finagent")
        return _handler
    except Exception:
        return None


def get_langchain_callbacks(session_id: str, scene: str = "credit_card") -> List[Any]:
    handler = _get_handler()
    if handler is None:
        return []
    try:
        handler.session_id = session_id
        handler.trace_name = f"finagent-{scene}"
    except Exception:
        pass
    return [handler]
