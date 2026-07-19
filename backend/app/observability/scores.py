"""V5.4 — Langfuse Scores (eval / manual)."""

from __future__ import annotations

from typing import Any, Dict, Optional, Union

import app.config as config_mod
from app.observability.client import get_langfuse_client, langfuse_enabled
from app.observability.context import get_observability_context


def langfuse_score_on_eval_enabled() -> bool:
    return bool(
        langfuse_enabled()
        and getattr(config_mod.settings, "langfuse_score_on_eval", False)
    )


def create_score(
    *,
    name: str,
    value: Union[float, str],
    trace_id: Optional[str] = None,
    session_id: Optional[str] = None,
    comment: Optional[str] = None,
    data_type: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> bool:
    """Create a Langfuse score. Returns True if submitted (best-effort)."""
    if not langfuse_enabled():
        return False
    client = get_langfuse_client()
    if client is None:
        return False

    ctx = get_observability_context()
    resolved_trace = trace_id
    if not resolved_trace and ctx:
        resolved_trace = ctx.trace_id
    if not resolved_trace:
        try:
            resolved_trace = client.get_current_trace_id()
        except Exception:
            resolved_trace = None

    try:
        kwargs: Dict[str, Any] = {
            "name": name,
            "value": value,
        }
        if resolved_trace:
            kwargs["trace_id"] = resolved_trace
        if session_id:
            kwargs["session_id"] = session_id
        if comment:
            kwargs["comment"] = comment
        if data_type:
            kwargs["data_type"] = data_type
        if metadata:
            kwargs["metadata"] = metadata
        client.create_score(**kwargs)
        return True
    except Exception:
        return False


def score_eval_case(
    *,
    case_id: str,
    passed: bool,
    duration_ms: float,
    category: str = "",
    trace_id: Optional[str] = None,
    session_id: Optional[str] = None,
) -> bool:
    if not langfuse_score_on_eval_enabled():
        return False
    ok = create_score(
        name="eval_passed",
        value=1.0 if passed else 0.0,
        data_type="BOOLEAN",
        trace_id=trace_id,
        session_id=session_id,
        comment=case_id,
        metadata={
            "case_id": case_id,
            "category": category,
            "duration_ms": duration_ms,
        },
    )
    create_score(
        name="eval_duration_ms",
        value=float(duration_ms),
        data_type="NUMERIC",
        trace_id=trace_id,
        session_id=session_id,
        comment=case_id,
        metadata={"case_id": case_id},
    )
    return ok
