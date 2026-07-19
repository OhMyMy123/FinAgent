"""V5.4 — Langfuse Prompt Management with local YAML fallback."""

from __future__ import annotations

from typing import Any, Optional

import app.config as config_mod
from app.observability.client import get_langfuse_client, langfuse_enabled


def langfuse_prompt_enabled() -> bool:
    return bool(
        langfuse_enabled() and getattr(config_mod.settings, "langfuse_prompt_enabled", False)
    )


def fetch_langfuse_prompt_text(
    name: str,
    *,
    label: str = "production",
    version: Optional[int] = None,
) -> Optional[dict[str, Any]]:
    """
    Fetch a text prompt from Langfuse.
    Returns {"template": str, "version": str, "source": "langfuse"} or None.
    """
    if not langfuse_prompt_enabled():
        return None
    client = get_langfuse_client()
    if client is None:
        return None
    try:
        kwargs: dict[str, Any] = {"name": name, "type": "text"}
        if version is not None:
            kwargs["version"] = int(version)
        else:
            kwargs["label"] = label
        prompt = client.get_prompt(**kwargs)
        # TextPromptClient: .prompt is raw string; .compile() applies variables
        template = getattr(prompt, "prompt", None)
        if template is None and hasattr(prompt, "compile"):
            template = prompt.compile()
        if not isinstance(template, str) or not template.strip():
            return None
        ver = getattr(prompt, "version", None)
        return {
            "template": template.strip(),
            "version": str(ver) if ver is not None else "langfuse",
            "source": "langfuse",
            "name": name,
        }
    except Exception:
        return None
