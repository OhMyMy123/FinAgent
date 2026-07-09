"""V1/V3.2 — 会话消息持久化 + LangGraph Checkpoint"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from langchain_core.messages import BaseMessage, messages_from_dict, messages_to_dict
from langgraph.checkpoint.memory import InMemorySaver

from app.config import settings

logger = logging.getLogger(__name__)

_redis_client = None
_langgraph_checkpointer = None
_langgraph_backend = "memory"

_CHECKPOINT_VALUE_KEYS = (
    "message",
    "session_id",
    "scene",
    "resolved_scene",
    "reply",
    "guard_passed",
    "guard_notes",
    "handoff",
    "mode",
    "workflow_id",
    "workflow_name",
    "agents_used",
    "current_agent",
    "step_outputs",
    "agents_completed",
    "routing_method",
    "routing_reason",
)


def _get_redis():
    global _redis_client
    if _redis_client is not None:
        return _redis_client
    if not settings.redis_url:
        return None
    try:
        import redis

        client = redis.from_url(settings.redis_url, decode_responses=True)
        client.ping()
        _redis_client = client
        return _redis_client
    except Exception:
        _redis_client = None
        return None


def message_store_backend() -> str:
    return "redis" if _get_redis() else "memory"


def _create_langgraph_checkpointer():
    global _langgraph_backend
    if settings.redis_url:
        try:
            from langgraph.checkpoint.redis import RedisSaver

            ttl_minutes = max(1, settings.redis_ttl_seconds // 60)
            saver = RedisSaver(
                redis_url=settings.redis_url,
                ttl={"default_ttl": ttl_minutes, "refresh_on_read": True},
            )
            saver.setup()
            _langgraph_backend = "redis"
            logger.info("LangGraph checkpoint backend: redis")
            return saver
        except Exception as exc:
            logger.warning(
                "LangGraph Redis checkpoint unavailable (%s), using memory",
                exc,
            )
    _langgraph_backend = "memory"
    return InMemorySaver()


def get_langgraph_checkpointer():
    global _langgraph_checkpointer
    if _langgraph_checkpointer is None:
        _langgraph_checkpointer = _create_langgraph_checkpointer()
    return _langgraph_checkpointer


def checkpoint_backend() -> str:
    get_langgraph_checkpointer()
    return _langgraph_backend


def thread_config(session_id: str) -> Dict[str, Any]:
    return {"configurable": {"thread_id": session_id}}


def workflow_thread_config(session_id: str) -> Dict[str, Any]:
    """工作流多节点 LangGraph 线程（与 orchestrator 主线程分离）。"""
    return {"configurable": {"thread_id": f"{session_id}::wf"}}


def reset_message_store_client() -> None:
    global _redis_client
    _redis_client = None


def reset_langgraph_checkpointer() -> None:
    global _langgraph_checkpointer, _langgraph_backend
    _langgraph_checkpointer = None
    _langgraph_backend = "memory"
    reset_message_store_client()


def _normalize_updated_at(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return str(value)


def _sanitize_checkpoint_values(values: Dict[str, Any]) -> Dict[str, Any]:
    sanitized: Dict[str, Any] = {}
    for key in _CHECKPOINT_VALUE_KEYS:
        if key in values:
            sanitized[key] = values[key]
    tool_calls = values.get("tool_calls")
    if tool_calls:
        sanitized["tool_call_count"] = len(tool_calls)
    return sanitized


def get_workflow_thread_checkpoint(session_id: str) -> Optional[Dict[str, Any]]:
    """查询工作流多节点 LangGraph checkpoint（thread_id = session_id::wf）。"""
    checkpointer = get_langgraph_checkpointer()
    checkpoint_tuple = checkpointer.get_tuple(workflow_thread_config(session_id))
    if checkpoint_tuple is None:
        return None

    checkpoint = checkpoint_tuple.checkpoint
    values = checkpoint.get("channel_values") or {}
    metadata = checkpoint_tuple.metadata or {}
    step_outputs = values.get("step_outputs") or {}
    agents_completed = values.get("agents_completed") or list(step_outputs.keys())
    return {
        "thread_id": f"{session_id}::wf",
        "checkpoint_id": checkpoint.get("id"),
        "workflow_id": values.get("workflow_id"),
        "current_agent": values.get("current_agent"),
        "agents_completed": agents_completed,
        "last_reply": values.get("reply"),
        "mode": values.get("mode"),
        "updated_at": _normalize_updated_at(metadata.get("ts") or metadata.get("created_at")),
        "values": _sanitize_checkpoint_values(values),
    }


def get_thread_checkpoint(session_id: str) -> Optional[Dict[str, Any]]:
    checkpointer = get_langgraph_checkpointer()
    checkpoint_tuple = checkpointer.get_tuple(thread_config(session_id))
    if checkpoint_tuple is None:
        wf_only = get_workflow_thread_checkpoint(session_id)
        if wf_only is None:
            return None
        return {
            "thread_id": session_id,
            "checkpoint_id": wf_only.get("checkpoint_id"),
            "scene": "credit_card",
            "workflow_id": wf_only.get("workflow_id"),
            "last_reply": wf_only.get("last_reply"),
            "guard_passed": True,
            "handoff": False,
            "mode": wf_only.get("mode"),
            "updated_at": wf_only.get("updated_at"),
            "values": wf_only.get("values") or {},
            "workflow_checkpoint": wf_only,
        }

    checkpoint = checkpoint_tuple.checkpoint
    values = checkpoint.get("channel_values") or {}
    metadata = checkpoint_tuple.metadata or {}
    result = {
        "thread_id": session_id,
        "checkpoint_id": checkpoint.get("id"),
        "scene": values.get("resolved_scene"),
        "workflow_id": values.get("workflow_id"),
        "last_reply": values.get("reply"),
        "guard_passed": values.get("guard_passed"),
        "handoff": values.get("handoff", False),
        "mode": values.get("mode"),
        "updated_at": _normalize_updated_at(metadata.get("ts") or metadata.get("created_at")),
        "values": _sanitize_checkpoint_values(values),
    }
    wf_ckpt = get_workflow_thread_checkpoint(session_id)
    if wf_ckpt:
        result["workflow_checkpoint"] = wf_ckpt
        if not result.get("workflow_id"):
            result["workflow_id"] = wf_ckpt.get("workflow_id")
        if wf_ckpt.get("current_agent"):
            result["values"]["current_agent"] = wf_ckpt["current_agent"]
        if wf_ckpt.get("agents_completed"):
            result["values"]["agents_completed"] = wf_ckpt["agents_completed"]
    return result


def delete_thread_checkpoint(session_id: str) -> None:
    checkpointer = get_langgraph_checkpointer()
    if hasattr(checkpointer, "delete_thread"):
        checkpointer.delete_thread(session_id)
        checkpointer.delete_thread(f"{session_id}::wf")


def load_messages(session_id: str) -> Optional[List[BaseMessage]]:
    client = _get_redis()
    if not client:
        return None
    raw = client.get(f"finagent:session:{session_id}")
    if not raw:
        return None
    try:
        data = json.loads(raw)
        return messages_from_dict(data)
    except Exception:
        return None


def save_messages(session_id: str, messages: List[BaseMessage], max_messages: int = 30) -> None:
    client = _get_redis()
    if not client:
        return
    trimmed = messages[-max_messages:]
    payload = json.dumps(messages_to_dict(trimmed), ensure_ascii=False)
    client.setex(f"finagent:session:{session_id}", settings.redis_ttl_seconds, payload)


def delete_session(session_id: str) -> None:
    client = _get_redis()
    if client:
        client.delete(f"finagent:session:{session_id}")
    delete_thread_checkpoint(session_id)
