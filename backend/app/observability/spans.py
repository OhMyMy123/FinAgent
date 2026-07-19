"""V5.4 — Typed observation spans (route / rag / tool / guard / llm)."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Dict, Iterator, Literal, Optional

from app.observability.client import get_langfuse_client, langfuse_enabled
from app.observability.context import get_observability_context

SpanType = Literal[
    "span",
    "agent",
    "tool",
    "chain",
    "retriever",
    "evaluator",
    "guardrail",
    "generation",
]


@contextmanager
def observe_span(
    name: str,
    *,
    as_type: SpanType = "span",
    input: Any = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Iterator[Any]:
    """
    Create a child observation when Langfuse is enabled.
    Yields the observation object (or None). Must never swallow business exceptions.
    """
    if not langfuse_enabled():
        yield None
        return
    client = get_langfuse_client()
    if client is None:
        yield None
        return

    ctx = get_observability_context()
    trace_context = None
    if ctx and ctx.trace_id:
        try:
            current = client.get_current_trace_id()
            if not current:
                trace_context = {"trace_id": ctx.trace_id}
        except Exception:
            trace_context = {"trace_id": ctx.trace_id}

    try:
        obs_cm = client.start_as_current_observation(
            name=name,
            as_type=as_type,
            trace_context=trace_context,
            input=input,
            metadata=metadata or {},
        )
    except Exception:
        yield None
        return

    with obs_cm as obs:
        yield obs


def update_span_output(obs: Any, output: Any, *, level: Optional[str] = None) -> None:
    if obs is None:
        return
    try:
        kwargs: Dict[str, Any] = {"output": output}
        if level:
            kwargs["level"] = level
        obs.update(**kwargs)
    except Exception:
        pass
