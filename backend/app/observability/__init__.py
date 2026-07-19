"""V5.4 — Langfuse observability (Trace + Prompt + Score)."""

from app.observability.client import (
    flush_langfuse,
    get_langfuse_client,
    langfuse_enabled,
    reset_langfuse_client,
)
from app.observability.context import (
    ObservabilityContext,
    ascii_safe_id,
    clear_observability_context,
    get_observability_context,
    set_observability_context,
    trace_chat_request,
)
from app.observability.prompts import fetch_langfuse_prompt_text, langfuse_prompt_enabled
from app.observability.scores import create_score, langfuse_score_on_eval_enabled, score_eval_case
from app.observability.spans import observe_span, update_span_output


def observability_health_payload() -> dict:
    return {
        "langfuse_enabled": langfuse_enabled(),
        "langfuse_prompt_enabled": langfuse_prompt_enabled(),
        "langfuse_score_on_eval": langfuse_score_on_eval_enabled(),
        "langfuse_tracing_ready": bool(get_langfuse_client() is not None) if langfuse_enabled() else False,
    }


__all__ = [
    "ObservabilityContext",
    "ascii_safe_id",
    "clear_observability_context",
    "create_score",
    "fetch_langfuse_prompt_text",
    "flush_langfuse",
    "get_langfuse_client",
    "get_observability_context",
    "langfuse_enabled",
    "langfuse_prompt_enabled",
    "langfuse_score_on_eval_enabled",
    "observability_health_payload",
    "observe_span",
    "reset_langfuse_client",
    "score_eval_case",
    "set_observability_context",
    "trace_chat_request",
    "update_span_output",
]
