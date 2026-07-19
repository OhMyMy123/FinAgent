"""V5.4 — Langfuse client bootstrap."""

from __future__ import annotations

import os
from typing import Any, Optional

import app.config as config_mod

_client: Any = None
_client_failed = False


def reset_langfuse_client() -> None:
    global _client, _client_failed
    _client = None
    _client_failed = False


def _apply_env() -> None:
    settings = config_mod.settings
    if settings.langfuse_public_key.strip():
        os.environ["LANGFUSE_PUBLIC_KEY"] = settings.langfuse_public_key.strip()
    if settings.langfuse_secret_key.strip():
        os.environ["LANGFUSE_SECRET_KEY"] = settings.langfuse_secret_key.strip()
    if settings.langfuse_host.strip():
        os.environ["LANGFUSE_HOST"] = settings.langfuse_host.strip()


def langfuse_enabled() -> bool:
    return bool(config_mod.settings.langfuse_enabled)


def get_langfuse_client() -> Optional[Any]:
    """Return a Langfuse client when keys are configured; else None."""
    global _client, _client_failed
    if not langfuse_enabled():
        return None
    if _client_failed:
        return None
    if _client is not None:
        return _client
    try:
        _apply_env()
        from langfuse import Langfuse

        settings = config_mod.settings
        _client = Langfuse(
            public_key=settings.langfuse_public_key.strip(),
            secret_key=settings.langfuse_secret_key.strip(),
            host=settings.langfuse_host.strip() or None,
        )
        return _client
    except Exception:
        _client_failed = True
        return None


def create_trace_id(*, seed: Optional[str] = None) -> Optional[str]:
    try:
        from langfuse import Langfuse

        return Langfuse.create_trace_id(seed=seed)
    except Exception:
        return None


def flush_langfuse() -> None:
    client = get_langfuse_client()
    if client is None:
        return
    try:
        client.flush()
    except Exception:
        pass
