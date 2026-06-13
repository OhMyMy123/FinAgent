"""V2.5 — 平台化响应构建与 Guard 结构化字段"""

from __future__ import annotations

import uuid
from typing import Any, Dict, List

from app.schemas import ToolCallRecord
from app.session_store import touch_session


def new_request_id() -> str:
    return str(uuid.uuid4())


def parse_guard_violations(guard_notes: str, guard_passed: bool) -> List[str]:
    if guard_passed or not guard_notes.strip():
        return []
    parts = [p.strip() for p in guard_notes.replace("\n", ";").split(";") if p.strip()]
    return parts or [guard_notes.strip()]


def _tools_used(tool_calls: List[Any]) -> List[str]:
    names: List[str] = []
    for tc in tool_calls or []:
        if isinstance(tc, ToolCallRecord):
            names.append(tc.name)
        elif isinstance(tc, dict):
            names.append(str(tc.get("name", "")))
        else:
            names.append(str(getattr(tc, "name", "")))
    return [n for n in names if n]


def build_platform_chat_response(raw: Dict[str, Any], request_id: str | None = None) -> Dict[str, Any]:
    rid = request_id or new_request_id()
    tool_calls = raw.get("tool_calls") or []
    guard_passed = bool(raw.get("guard_passed", True))
    guard_notes = str(raw.get("guard_notes") or "")

    touch_session(
        raw["session_id"],
        scene=str(raw.get("scene") or "credit_card"),
        message_count=None,
    )

    return {
        **raw,
        "request_id": rid,
        "tools_used": _tools_used(tool_calls),
        "guard_violations": parse_guard_violations(guard_notes, guard_passed),
    }
