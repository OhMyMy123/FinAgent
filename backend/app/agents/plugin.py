"""V2.2 — YAML 插件场景 Agent（Mock + 可选 LLM）"""

import json
from functools import lru_cache
from typing import Any, AsyncIterator, Dict, List

from langchain.agents import create_agent
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI

from app.config import settings
from app.hitl.gate import is_hitl_pending
from app.scene_registry import SceneDefinition, match_mock_rule
from app.schemas import ToolCallRecord
from app.session_store import append_turn_history
from app.streaming import emit_text_tokens
from app.tools.registry import invoke_tool
from app.tracing import get_langchain_callbacks


def _format_args(rule_args: Dict[str, Any], message: str) -> Dict[str, Any]:
    formatted: Dict[str, Any] = {}
    for key, value in rule_args.items():
        if isinstance(value, str) and "{message}" in value:
            formatted[key] = value.replace("{message}", message)
        else:
            formatted[key] = value
    if "query" not in formatted and "query" in rule_args:
        formatted["query"] = message
    return formatted


def _format_product_reply(scene: SceneDefinition, data: Dict[str, Any]) -> str:
    products = data.get("products", [])
    if not products:
        return f"暂未检索到匹配的理财产品，请调整关键词或联系理财经理。\n\n{scene.disclaimer}"

    lines = []
    for p in products:
        lines.append(
            f"- **{p['name']}**（{p.get('category', '')}，{p.get('risk_level', '')}）\n"
            f"  {p.get('yield_desc', '')}，起购 {p.get('min_amount', 0)} 元"
        )
    body = "根据您的需求，为您检索到以下产品：\n" + "\n".join(lines)
    return f"{body}\n\n{scene.disclaimer}"


def _summarize_tool(name: str, data: Dict[str, Any]) -> str:
    if name == "search_wealth_products":
        return f"命中 {data.get('count', 0)} 款产品"
    return str(data)[:120]


def run_plugin_turn(scene: SceneDefinition, message: str, session_id: str) -> Dict[str, Any]:
    if settings.use_mock_agent:
        result = _run_mock_plugin(scene, message)
        append_turn_history(session_id, message, result["reply"])
        return result
    return _run_llm_plugin(scene, message, session_id)


def _run_mock_plugin(scene: SceneDefinition, message: str) -> Dict[str, Any]:
    rule = match_mock_rule(scene, message)
    if not rule:
        return {
            "reply": f"暂未配置该问题的处理规则。\n\n{scene.disclaimer}",
            "tool_calls": [],
            "guard_passed": True,
            "guard_notes": "插件场景无匹配 mock_rule",
            "mode": "mock",
            "citations": [],
        }

    args = _format_args(rule.args, message)
    if "query" not in args:
        args["query"] = message
    data = invoke_tool(rule.tool, args)
    if data.get("code") == "tool_forbidden":
        err = str(data.get("error") or "Tool 无权限")
        return {
            "reply": f"{err}\n\n{scene.disclaimer}",
            "tool_calls": [
                ToolCallRecord(
                    name=rule.tool,
                    args=args,
                    result_summary=err,
                    denied=True,
                )
            ],
            "guard_passed": False,
            "guard_notes": "Tool ACL 拒绝调用",
            "mode": "mock",
            "citations": [],
            "handoff": False,
        }
    if is_hitl_pending(data):
        pending = data.get("pending_action") or {}
        return {
            "reply": str(data.get("message") or "该操作需您确认后才会执行。"),
            "tool_calls": [
                ToolCallRecord(
                    name=rule.tool,
                    args=args,
                    result_summary="待用户确认",
                    pending=True,
                )
            ],
            "guard_passed": True,
            "guard_notes": "HITL 待确认",
            "mode": "mock",
            "citations": [],
            "handoff": False,
            "awaiting_confirmation": True,
            "pending_action": pending,
        }
    raw = json.dumps(data, ensure_ascii=False)
    tool_calls = [
        ToolCallRecord(
            name=rule.tool,
            args=args,
            result_summary=_summarize_tool(rule.tool, data),
        )
    ]
    reply = _format_product_reply(scene, data)
    return {
        "reply": reply,
        "tool_calls": tool_calls,
        "guard_passed": True,
        "guard_notes": f"YAML 插件场景 {scene.id} Mock",
        "mode": "mock",
        "citations": [{"id": p["id"], "title": p["name"], "category": p.get("category", "")} for p in data.get("products", [])],
        "handoff": False,
    }


@lru_cache(maxsize=8)
def _get_plugin_agent(system_prompt: str, tool_names: tuple[str, ...]):
    from langchain_core.tools import StructuredTool
    from pydantic import BaseModel, Field

    tools = []
    for name in tool_names:
        fn = lambda query="", risk_level="", _n=name: json.dumps(
            invoke_tool(_n, {"query": query, "risk_level": risk_level}),
            ensure_ascii=False,
        )

        class ProductSearchInput(BaseModel):
            query: str = Field(default="", description="检索关键词")
            risk_level: str = Field(default="", description="风险偏好，如稳健")

        tools.append(
            StructuredTool.from_function(
                func=fn,
                name=name,
                description=f"检索工具 {name}",
                args_schema=ProductSearchInput,
            )
        )

    llm = ChatOpenAI(
        model=settings.openai_model,
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
        temperature=0.2,
    )
    return create_agent(model=llm, tools=tools, system_prompt=system_prompt)


def _run_llm_plugin(scene: SceneDefinition, message: str, session_id: str) -> Dict[str, Any]:
    tool_names = tuple(t.implementation for t in scene.tools)
    prompt = scene.system_prompt or f"你是 {scene.name}。"
    if scene.disclaimer:
        prompt += f"\n末尾必须加：{scene.disclaimer}"

    agent = _get_plugin_agent(prompt, tool_names)
    callbacks = get_langchain_callbacks(session_id, scene=scene.id)
    config = {"configurable": {"thread_id": f"{scene.id}-{session_id}"}, "callbacks": callbacks}
    result = agent.invoke({"messages": [HumanMessage(content=message)]}, config=config)
    messages = result.get("messages", [])
    reply = ""
    tool_calls: List[ToolCallRecord] = []
    for msg in reversed(messages):
        if getattr(msg, "content", None) and not getattr(msg, "tool_calls", None):
            reply = str(msg.content)
            break
    for msg in messages:
        if getattr(msg, "tool_calls", None):
            for tc in msg.tool_calls:
                tool_calls.append(
                    ToolCallRecord(
                        name=tc.get("name", ""),
                        args=tc.get("args", {}),
                        result_summary="LLM 插件 Tool 调用",
                    )
                )
    if scene.disclaimer and scene.disclaimer not in reply:
        reply = reply.rstrip() + f"\n\n{scene.disclaimer}"
    return {
        "reply": reply or "抱歉，暂时无法回答。",
        "tool_calls": tool_calls,
        "guard_passed": True,
        "guard_notes": f"YAML 插件场景 {scene.id} LLM",
        "mode": "llm",
        "citations": [],
    }


async def astream_plugin_turn(
    scene: SceneDefinition, message: str, session_id: str
) -> AsyncIterator[Dict[str, Any]]:
    result = run_plugin_turn(scene, message, session_id)
    for tc in result["tool_calls"]:
        yield {
            "type": "tool",
            "name": tc.name,
            "args": tc.args,
            "result_summary": tc.result_summary,
            "denied": tc.denied,
        }
    async for token in emit_text_tokens(result["reply"], chunk_size=2, delay_seconds=0.03):
        yield token
    yield {
        "type": "done",
        "session_id": session_id,
        "scene": scene.id,
        "mode": result["mode"],
        "guard_passed": result["guard_passed"],
        "guard_notes": result["guard_notes"],
        "handoff": result.get("handoff", False),
        "awaiting_confirmation": result.get("awaiting_confirmation", False),
        "pending_action": result.get("pending_action"),
        "handoff_ticket_id": result.get("handoff_ticket_id"),
        "citations": result.get("citations", []),
        "tool_calls": [tc.model_dump() for tc in result["tool_calls"]],
        "reply": result["reply"],
    }
