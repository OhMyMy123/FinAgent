"""V2.2/V2.3/V3.2 — LangGraph 编排（YAML 场景 + 合规 Guard + Checkpoint）"""

import asyncio
import uuid
from typing import Any, AsyncIterator, Dict, Optional, TypedDict

from langgraph.graph import END, StateGraph

from app.agents.credit_card import astream_credit_card_turn, run_credit_card_turn
from app.agents.plugin import astream_plugin_turn, run_plugin_turn
from app.agents.teller import astream_teller_turn, run_teller_turn
from app.cache.semantic_cache import (
    lookup_semantic_cache,
    should_cache_result,
    store_semantic_cache,
)
from app.checkpoint import get_thread_checkpoint, thread_config
from app.config import settings
from app.guard import check_user_input, validate_scene_reply
from app.hitl.context import set_hitl_context
from app.hitl.handoff import enrich_handoff_response
from app.scene_registry import get_scene, resolve_scene
from app.schemas import ToolCallRecord
from app.session_store import append_turn_history, get_session_user_id, touch_session
from app.workflows.llm_router import WorkflowRouteResult, apply_route_to_result, resolve_workflow
from app.workflows.runner import astream_workflow_turn, run_workflow


class OrchestratorState(TypedDict, total=False):
    message: str
    session_id: str
    scene: str
    user_id: str
    resolved_scene: str
    workflow_id: str
    workflow_name: str
    agents_used: list
    routing_method: str
    routing_reason: str
    reply: str
    tool_calls: list
    guard_passed: bool
    guard_notes: str
    handoff: bool
    mode: str
    citations: list
    awaiting_confirmation: bool
    pending_action: dict
    handoff_ticket_id: str
    cache_hit: bool
    cache_score: float


def _resolve_cache_user(sid: str, user_id: Optional[str] = None) -> str:
    uid = (user_id or "").strip() or (get_session_user_id(sid) or "")
    return uid.strip() or "anonymous"


def _cache_hit_state(cached: Dict[str, Any], mode: str) -> Dict[str, Any]:
    state = {
        "reply": cached.get("reply", ""),
        "tool_calls": cached.get("tool_calls") or [],
        "guard_passed": cached.get("guard_passed", True),
        "guard_notes": cached.get("guard_notes", "semantic_cache hit"),
        "handoff": False,
        "mode": cached.get("mode") or mode,
        "citations": cached.get("citations") or [],
        "cache_hit": True,
        "cache_score": cached.get("cache_score"),
        "awaiting_confirmation": False,
    }
    if cached.get("workflow_id"):
        state["workflow_id"] = cached["workflow_id"]
    if cached.get("workflow_name"):
        state["workflow_name"] = cached["workflow_name"]
    if cached.get("agents_used"):
        state["agents_used"] = cached["agents_used"]
    if cached.get("routing_method"):
        state["routing_method"] = cached["routing_method"]
    if cached.get("routing_reason"):
        state["routing_reason"] = cached["routing_reason"]
    return state


def _maybe_store_cache(
    message: str,
    *,
    user_id: str,
    scene: str,
    result: Dict[str, Any],
) -> None:
    if not should_cache_result(result):
        return
    store_semantic_cache(
        message,
        user_id=user_id,
        scene=scene,
        reply=result.get("reply", ""),
        mode=str(result.get("mode") or "mock"),
        tool_calls=result.get("tool_calls") or [],
        citations=result.get("citations") or [],
        guard_passed=bool(result.get("guard_passed", True)),
        guard_notes=str(result.get("guard_notes") or ""),
        workflow_id=result.get("workflow_id"),
        workflow_name=result.get("workflow_name"),
        agents_used=result.get("agents_used") or [],
        routing_method=result.get("routing_method"),
        routing_reason=result.get("routing_reason"),
    )


def _turn_result_to_state(result: Dict[str, Any]) -> Dict[str, Any]:
    state = {
        "reply": result["reply"],
        "tool_calls": [tc.model_dump() if hasattr(tc, "model_dump") else tc for tc in result["tool_calls"]],
        "guard_passed": result["guard_passed"],
        "guard_notes": result["guard_notes"],
        "handoff": result.get("handoff", False),
        "mode": result["mode"],
        "citations": result.get("citations", []),
    }
    if result.get("workflow_id"):
        state["workflow_id"] = result["workflow_id"]
    if result.get("workflow_name"):
        state["workflow_name"] = result["workflow_name"]
    if result.get("agents_used"):
        state["agents_used"] = result["agents_used"]
    if result.get("routing_method"):
        state["routing_method"] = result["routing_method"]
    if result.get("routing_reason"):
        state["routing_reason"] = result["routing_reason"]
    if result.get("awaiting_confirmation"):
        state["awaiting_confirmation"] = True
        state["pending_action"] = result.get("pending_action") or {}
    if result.get("handoff_ticket_id"):
        state["handoff_ticket_id"] = result["handoff_ticket_id"]
    if result.get("cache_hit"):
        state["cache_hit"] = True
        if result.get("cache_score") is not None:
            state["cache_score"] = result["cache_score"]
    return state


def dispatch_turn(scene_id: str, message: str, session_id: str) -> Dict[str, Any]:
    scene = get_scene(scene_id)
    if scene is None:
        raise ValueError(f"未知场景: {scene_id}")

    if scene.handler == "builtin:credit_card":
        return run_credit_card_turn(message, session_id)
    if scene.handler == "builtin:teller":
        return run_teller_turn(message, session_id)
    if scene.is_plugin:
        return run_plugin_turn(scene, message, session_id)
    raise ValueError(f"不支持的场景 handler: {scene.handler}")


def _apply_output_guard(message: str, scene_id: str, result: Dict[str, Any]) -> Dict[str, Any]:
    tool_calls = result.get("tool_calls") or []
    if tool_calls and isinstance(tool_calls[0], dict):
        tool_records = [ToolCallRecord(**tc) for tc in tool_calls]
    else:
        tool_records = list(tool_calls)

    validation = validate_scene_reply(
        reply=result.get("reply", ""),
        scene_id=scene_id,
        user_message=message,
        tool_calls=tool_records,
        citations=result.get("citations"),
        facts=result.get("_facts"),
    )
    result["reply"] = validation.reply
    result["guard_passed"] = validation.passed
    result["guard_notes"] = validation.notes
    result["handoff"] = result.get("handoff", False) or validation.handoff
    result.pop("_facts", None)
    return result


def _input_intercept_result(
    sid: str, resolved: str, input_guard, mode: str
) -> Dict[str, Any]:
    return {
        "session_id": sid,
        "reply": input_guard.reply,
        "tool_calls": [],
        "mode": mode,
        "guard_passed": input_guard.passed,
        "guard_notes": input_guard.notes,
        "handoff": input_guard.handoff,
        "scene": resolved,
        "citations": [],
    }


async def astream_turn(
    message: str,
    scene_id: str,
    session_id: str,
    route: Optional[WorkflowRouteResult] = None,
) -> AsyncIterator[Dict[str, Any]]:
    scene = get_scene(scene_id)
    if scene is None:
        raise ValueError(f"未知场景: {scene_id}")

    if route is None:
        route = resolve_workflow(message, scene_id, session_id)
    if route.workflow_id:
        async for event in astream_workflow_turn(route.workflow_id, message, session_id):
            if event.get("type") == "done":
                apply_route_to_result(event, route)
            yield event
        return

    if scene.handler == "builtin:credit_card":
        async for event in astream_credit_card_turn(message, session_id):
            yield event
    elif scene.handler == "builtin:teller":
        async for event in astream_teller_turn(message, session_id):
            yield event
    elif scene.is_plugin:
        async for event in astream_plugin_turn(scene, message, session_id):
            yield event
    else:
        raise ValueError(f"不支持的场景 handler: {scene.handler}")


def _route_node(state: OrchestratorState) -> OrchestratorState:
    from app.observability import observe_span, update_span_output

    with observe_span(
        "route.resolve_scene",
        as_type="chain",
        input={"message": state.get("message", "")[:200], "scene": state.get("scene")},
    ) as obs:
        resolved = resolve_scene(state["message"], state.get("scene", "auto"))
        update_span_output(obs, {"resolved_scene": resolved})
        return {"resolved_scene": resolved}


def _run_scene_node(state: OrchestratorState) -> OrchestratorState:
    message = state["message"]
    scene_id = state["resolved_scene"]
    sid = state["session_id"]
    cache_user = _resolve_cache_user(sid, state.get("user_id"))
    mode = "mock" if settings.use_mock_agent else "llm"

    input_guard = check_user_input(message, scene_id)
    if input_guard.intercept:
        intercept = _input_intercept_result(
            sid,
            scene_id,
            input_guard,
            mode,
        )
        if input_guard.handoff:
            intercept = enrich_handoff_response(intercept, message, sid)
        return _turn_result_to_state(intercept)

    cached = lookup_semantic_cache(message, user_id=cache_user, scene=scene_id)
    if cached:
        append_turn_history(sid, message, cached["reply"])
        hit = _cache_hit_state(cached, mode)
        return _turn_result_to_state(hit)

    workflow_id = resolve_workflow(message, scene_id, sid)
    if workflow_id.workflow_id:
        result = run_workflow(workflow_id.workflow_id, message, sid)
        apply_route_to_result(result, workflow_id)
        if not result.get("awaiting_confirmation"):
            result = _apply_output_guard(message, scene_id, result)
        else:
            result.setdefault("guard_passed", True)
            result.setdefault("guard_notes", "HITL 待确认")
        _maybe_store_cache(message, user_id=cache_user, scene=scene_id, result=result)
        return _turn_result_to_state(result)

    result = dispatch_turn(scene_id, message, sid)
    apply_route_to_result(result, workflow_id)
    if not result.get("awaiting_confirmation"):
        result = _apply_output_guard(message, scene_id, result)
    else:
        result.setdefault("guard_passed", True)
        result.setdefault("guard_notes", "HITL 待确认")
    _maybe_store_cache(message, user_id=cache_user, scene=scene_id, result=result)
    return _turn_result_to_state(result)


_graph = None


def _get_graph():
    global _graph
    if _graph is not None:
        return _graph
    from app.checkpoint import get_langgraph_checkpointer

    graph = StateGraph(OrchestratorState)
    graph.add_node("route", _route_node)
    graph.add_node("run_scene", _run_scene_node)
    graph.set_entry_point("route")
    graph.add_edge("route", "run_scene")
    graph.add_edge("run_scene", END)
    _graph = graph.compile(checkpointer=get_langgraph_checkpointer())
    return _graph


def reset_orchestrator_graph() -> None:
    global _graph
    _graph = None


def _persist_turn_checkpoint(
    session_id: str,
    message: str,
    scene: str,
    resolved_scene: str,
    result: Dict[str, Any],
) -> None:
    graph = _get_graph()
    graph.update_state(
        thread_config(session_id),
        {
            "message": message,
            "session_id": session_id,
            "scene": scene,
            "resolved_scene": resolved_scene,
            "reply": result.get("reply", ""),
            "tool_calls": result.get("tool_calls") or [],
            "guard_passed": result.get("guard_passed", True),
            "guard_notes": result.get("guard_notes", ""),
            "handoff": result.get("handoff", False),
            "mode": result.get("mode", "mock"),
            "citations": result.get("citations") or [],
            "workflow_id": result.get("workflow_id"),
            "workflow_name": result.get("workflow_name"),
            "agents_used": result.get("agents_used") or [],
            "routing_method": result.get("routing_method"),
            "routing_reason": result.get("routing_reason"),
            "current_agent": result.get("current_agent"),
        },
        as_node="run_scene",
    )


def get_orchestrator_checkpoint(session_id: str) -> Optional[Dict[str, Any]]:
    return get_thread_checkpoint(session_id)


def _to_tool_records(raw: list) -> list[ToolCallRecord]:
    return [ToolCallRecord(**item) if isinstance(item, dict) else item for item in raw]


def run_orchestrator(
    message: str,
    session_id: Optional[str] = None,
    scene: str = "auto",
    user_id: Optional[str] = None,
) -> Dict[str, Any]:
    sid = session_id or str(uuid.uuid4())
    set_hitl_context(session_id=sid, scene=scene)
    graph = _get_graph()
    state = graph.invoke(
        {
            "message": message,
            "session_id": sid,
            "scene": scene,
            "user_id": user_id or "",
        },
        config=thread_config(sid),
    )
    resolved = state.get("resolved_scene", "credit_card")
    if user_id:
        touch_session(sid, scene=resolved, user_id=user_id)
    return {
        "session_id": sid,
        "reply": state.get("reply", ""),
        "tool_calls": _to_tool_records(state.get("tool_calls", [])),
        "mode": state.get("mode", "mock"),
        "guard_passed": state.get("guard_passed", True),
        "guard_notes": state.get("guard_notes", ""),
        "handoff": state.get("handoff", False),
        "scene": resolved,
        "citations": state.get("citations", []),
        "workflow_id": state.get("workflow_id"),
        "workflow_name": state.get("workflow_name"),
        "agents_used": state.get("agents_used") or [],
        "routing_method": state.get("routing_method"),
        "routing_reason": state.get("routing_reason"),
        "awaiting_confirmation": state.get("awaiting_confirmation", False),
        "pending_action": state.get("pending_action"),
        "handoff_ticket_id": state.get("handoff_ticket_id"),
        "cache_hit": bool(state.get("cache_hit")),
        "cache_score": state.get("cache_score"),
    }


async def aiter_agent_stream(
    message: str,
    session_id: Optional[str] = None,
    scene: str = "auto",
    user_id: Optional[str] = None,
) -> AsyncIterator[Dict[str, Any]]:
    sid = session_id or str(uuid.uuid4())
    set_hitl_context(session_id=sid, scene=scene)
    resolved = resolve_scene(message, scene)
    mode = "mock" if settings.use_mock_agent else "llm"

    input_guard = check_user_input(message, resolved)
    if input_guard.intercept:
        yield {"type": "meta", "session_id": sid, "scene": resolved, "mode": mode}
        await asyncio.sleep(0)
        from app.streaming import emit_text_tokens

        intercept = _input_intercept_result(sid, resolved, input_guard, mode)
        if input_guard.handoff:
            intercept = enrich_handoff_response(intercept, message, sid)
        async for token in emit_text_tokens(intercept["reply"], chunk_size=2, delay_seconds=0.03):
            yield token
        done_payload = {
            "type": "done",
            "session_id": sid,
            "scene": resolved,
            "mode": mode,
            "guard_passed": intercept["guard_passed"],
            "guard_notes": intercept["guard_notes"],
            "handoff": intercept["handoff"],
            "handoff_ticket_id": intercept.get("handoff_ticket_id"),
            "citations": [],
            "tool_calls": [],
            "reply": intercept["reply"],
            "awaiting_confirmation": False,
        }
        _persist_turn_checkpoint(
            sid,
            message,
            scene,
            resolved,
            intercept,
        )
        if user_id:
            touch_session(sid, scene=resolved, user_id=user_id)
        yield done_payload
        return

    cache_user = _resolve_cache_user(sid, user_id)
    cached = lookup_semantic_cache(message, user_id=cache_user, scene=resolved)
    if cached:
        from app.streaming import emit_text_tokens

        yield {
            "type": "meta",
            "session_id": sid,
            "scene": resolved,
            "mode": cached.get("mode") or mode,
            "cache_hit": True,
        }
        await asyncio.sleep(0)
        append_turn_history(sid, message, cached["reply"])
        async for token in emit_text_tokens(cached["reply"], chunk_size=2, delay_seconds=0.02):
            yield token
        hit = _cache_hit_state(cached, mode)
        _persist_turn_checkpoint(sid, message, scene, resolved, hit)
        if user_id:
            touch_session(sid, scene=resolved, user_id=user_id)
        yield {
            "type": "done",
            "session_id": sid,
            "scene": resolved,
            **hit,
        }
        return

    yield {"type": "meta", "session_id": sid, "scene": resolved, "mode": mode}
    await asyncio.sleep(0)

    route = resolve_workflow(message, resolved, sid)

    streamed_text = ""
    done_event: Optional[Dict[str, Any]] = None

    async for event in astream_turn(message, resolved, sid, route=route):
        if event.get("type") == "token":
            streamed_text += event.get("content", "")
            yield event
        elif event.get("type") == "tool":
            yield event
        elif event.get("type") == "agent":
            yield event
        elif event.get("type") == "done":
            done_event = event
        elif event.get("type") == "replace":
            streamed_text = event.get("content", streamed_text)
            yield event
        await asyncio.sleep(0)

    if done_event:
        tool_raw = done_event.get("tool_calls") or []
        tool_records = [ToolCallRecord(**t) if isinstance(t, dict) else t for t in tool_raw]
        final_reply = done_event.get("reply") or streamed_text
        if not done_event.get("awaiting_confirmation"):
            validation = validate_scene_reply(
                reply=final_reply,
                scene_id=resolved,
                user_message=message,
                tool_calls=tool_records,
                citations=done_event.get("citations"),
            )
            if validation.reply != streamed_text and validation.reply != final_reply:
                from app.streaming import emit_guard_replace

                async for ev in emit_guard_replace(streamed_text, validation.reply):
                    yield ev
            done_event["reply"] = validation.reply
            done_event["guard_passed"] = validation.passed
            done_event["guard_notes"] = validation.notes
            done_event["handoff"] = done_event.get("handoff", False) or validation.handoff
        if not done_event.get("routing_method"):
            apply_route_to_result(done_event, route)
        _persist_turn_checkpoint(
            sid,
            message,
            scene,
            resolved,
            {
                "reply": done_event.get("reply", ""),
                "tool_calls": done_event.get("tool_calls") or [],
                "guard_passed": done_event.get("guard_passed", True),
                "guard_notes": done_event.get("guard_notes", ""),
                "handoff": done_event.get("handoff", False),
                "mode": done_event.get("mode", mode),
                "citations": done_event.get("citations") or [],
                "workflow_id": done_event.get("workflow_id"),
                "workflow_name": done_event.get("workflow_name"),
                "agents_used": done_event.get("agents_used") or [],
                "routing_method": done_event.get("routing_method"),
                "routing_reason": done_event.get("routing_reason"),
                "awaiting_confirmation": done_event.get("awaiting_confirmation", False),
                "pending_action": done_event.get("pending_action"),
                "handoff_ticket_id": done_event.get("handoff_ticket_id"),
            },
        )
        _maybe_store_cache(message, user_id=cache_user, scene=resolved, result=done_event)
        if user_id:
            touch_session(sid, scene=resolved, user_id=user_id)
        if done_event.get("workflow_id"):
            done_event.setdefault("agents_used", [])
        yield done_event
    else:
        yield {
            "type": "error",
            "session_id": sid,
            "scene": resolved,
            "message": "Agent 未完成本轮对话，请重试",
        }
