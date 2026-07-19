"""网点柜员 B 端 Agent — RAG 知识库问答"""

import json
from functools import lru_cache
from typing import Any, AsyncIterator, Dict, List, Tuple
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.config import settings
from app.model_gateway import get_chat_model
from app.rag.citations import (
    documents_to_citations,
    extract_rag_meta,
    parse_kb_tool_payload,
    summarize_rag_tool_result,
)
from app.schemas import ToolCallRecord
from app.session_store import append_turn_history, get_history, save_history
from app.context import prepare_llm_messages
from app.tools.kbase import search_teller_knowledge
from app.tracing import build_run_config
from app.streaming import emit_text_tokens, message_chunk_text
from app.prompts import load_prompt, render_prompt

_PROMPT = load_prompt("teller")
TELLER_DISCLAIMER = str(
    (_PROMPT.meta.get("defaults") or {}).get("disclaimer")
    or "以上内容来自内部业务手册，具体操作以最新制度及主管复核为准。"
)


def _system_prompt() -> str:
    return render_prompt("teller", disclaimer=TELLER_DISCLAIMER)


def _build_tools():
    from langchain_core.tools import StructuredTool
    from pydantic import BaseModel, Field

    class KbSearchInput(BaseModel):
        query: str = Field(description="检索问题，如「大额取款预约流程」")
        top_k: int = Field(default=3, description="返回条数")

    def kb_search(query: str, top_k: int = 3) -> str:
        return json.dumps(search_teller_knowledge(query, top_k), ensure_ascii=False)

    return [
        StructuredTool.from_function(
            func=kb_search,
            name="search_teller_knowledge",
            description="检索柜员业务知识库（开户、挂失、购汇、理财双录等）",
            args_schema=KbSearchInput,
        ),
    ]


def _summarize_tool_result(result: str, tool_name: str = "") -> str:
    if tool_name == "search_teller_knowledge":
        return summarize_rag_tool_result(result)
    try:
        data = json.loads(result)
    except json.JSONDecodeError:
        return result[:200]
    docs = data.get("documents", [])
    if not docs:
        return "未命中知识库"
    return f"命中 {len(docs)} 条：{docs[0].get('title', '')}"


def _kb_tool_record(name: str, args: dict, raw: str) -> ToolCallRecord:
    citations, rag_meta = parse_kb_tool_payload(raw)
    return ToolCallRecord(
        name=name,
        args=args,
        result_summary=summarize_rag_tool_result(raw) if raw else "未命中知识库",
        rag_meta=rag_meta,
    )


def _extract_tool_calls(messages: list, since_index: int = 0) -> Tuple[List[ToolCallRecord], List[dict]]:
    tool_results: Dict[str, str] = {}
    slice_msgs = messages[since_index:]
    for msg in slice_msgs:
        if isinstance(msg, ToolMessage):
            tool_results[msg.tool_call_id] = str(msg.content)

    records: List[ToolCallRecord] = []
    citations: List[dict] = []
    for msg in slice_msgs:
        if not isinstance(msg, AIMessage) or not msg.tool_calls:
            continue
        for tc in msg.tool_calls:
            name = tc.get("name", "")
            args = tc.get("args", {})
            if not isinstance(args, dict):
                args = {"input": args}
            raw = tool_results.get(tc.get("id", ""), "")
            if name == "search_teller_knowledge":
                records.append(_kb_tool_record(name, args, raw))
            else:
                records.append(
                    ToolCallRecord(
                        name=name,
                        args=args,
                        result_summary=_summarize_tool_result(raw, name),
                    )
                )
            if raw and name == "search_teller_knowledge":
                try:
                    data = json.loads(raw)
                    citations.extend(documents_to_citations(data.get("documents", [])))
                except json.JSONDecodeError:
                    pass
    return records, citations


def _extract_reply(messages: list) -> str:
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and msg.content and not msg.tool_calls:
            content = msg.content
            if isinstance(content, str):
                return content
    return "抱歉，暂未找到相关业务指引，请咨询网点主管。"


@lru_cache(maxsize=1)
def _get_llm_agent():
    llm = get_chat_model("chat")
    return create_agent(
        model=llm,
        tools=_build_tools(),
        system_prompt=_system_prompt(),
    )


def _format_mock_reply(docs: List[dict]) -> str:
    if not docs:
        return f"未在知识库中找到与您问题匹配的内容，请尝试换关键词或联系合规岗。\n\n{TELLER_DISCLAIMER}"
    lines = []
    for d in docs[:2]:
        lines.append(f"**{d['title']}**（{d.get('category', '')}）\n{d['content']}")
    cite = "、".join(f"【来源：{d['title']}】" for d in docs[:2])
    return "\n\n".join(lines) + f"\n\n{cite}\n\n{TELLER_DISCLAIMER}"


def run_mock_turn(message: str, session_id: str) -> Tuple[str, List[ToolCallRecord], List[dict]]:
    result = search_teller_knowledge(message, top_k=3)
    if result.get("code") == "tool_forbidden":
        err = str(result.get("error") or "Tool 无权限")
        return (
            f"{err}\n\n{TELLER_DISCLAIMER}",
            [
                ToolCallRecord(
                    name="search_teller_knowledge",
                    args={"query": message, "top_k": 3},
                    result_summary=err,
                    denied=True,
                )
            ],
            [],
        )
    raw = json.dumps(result, ensure_ascii=False)
    docs = result.get("documents", [])
    tool_calls = [
        _kb_tool_record(
            "search_teller_knowledge",
            {"query": message, "top_k": 3},
            raw,
        )
    ]
    citations = documents_to_citations(docs)
    reply = _format_mock_reply(docs)
    return reply, tool_calls, citations


async def _astream_llm_turn(
    message: str, session_id: str
) -> AsyncIterator[Dict[str, Any]]:
    agent = _get_llm_agent()
    full_history = get_history(session_id)
    history = prepare_llm_messages(full_history)
    prior_len = len(history)
    user_msg = HumanMessage(content=message)
    config = build_run_config(
        session_id, scene="teller", thread_id=f"teller-{session_id}"
    )

    seen_tool_ids: set[str] = set()
    final_messages: List = list(history) + [user_msg]
    citations: List[dict] = []

    async for event in agent.astream_events(
        {"messages": history + [user_msg]},
        config=config,
        version="v2",
    ):
        kind = event.get("event")
        if kind == "on_chat_model_stream":
            chunk = event.get("data", {}).get("chunk")
            text = message_chunk_text(chunk) if chunk else ""
            if text:
                yield {"type": "token", "content": text}
        elif kind == "on_tool_end":
            run_id = event.get("run_id", "")
            if run_id in seen_tool_ids:
                continue
            seen_tool_ids.add(run_id)
            tool_name = event.get("name", "")
            data = event.get("data", {}) or {}
            output = data.get("output", "")
            args = data.get("input", {})
            if not isinstance(args, dict):
                args = {"input": args}
            rag_meta = None
            if tool_name == "search_teller_knowledge":
                try:
                    rag_meta = extract_rag_meta(json.loads(str(output)))
                except json.JSONDecodeError:
                    rag_meta = None
            yield {
                "type": "tool",
                "name": tool_name,
                "args": args,
                "result_summary": _summarize_tool_result(str(output), tool_name),
                "rag_meta": rag_meta,
            }
            if tool_name == "search_teller_knowledge":
                try:
                    payload = json.loads(str(output))
                    citations.extend(documents_to_citations(payload.get("documents", [])))
                except json.JSONDecodeError:
                    pass
        elif kind == "on_chain_end":
            output = event.get("data", {}).get("output")
            if isinstance(output, dict) and output.get("messages"):
                final_messages = output["messages"]

    delta = final_messages[prior_len:]
    save_history(session_id, list(full_history) + list(delta))
    tool_calls, citations = _extract_tool_calls(final_messages, since_index=prior_len)
    reply = _extract_reply(final_messages[prior_len:])
    if TELLER_DISCLAIMER not in reply:
        reply = reply.rstrip() + f"\n\n{TELLER_DISCLAIMER}"

    yield {
        "type": "done",
        "session_id": session_id,
        "scene": "teller",
        "mode": "llm",
        "guard_passed": True,
        "guard_notes": "",
        "citations": citations,
        "tool_calls": [tc.model_dump() for tc in tool_calls],
        "reply": reply,
    }


async def _astream_mock_turn(
    message: str, session_id: str
) -> AsyncIterator[Dict[str, Any]]:
    reply, tool_calls, citations = run_mock_turn(message, session_id)
    for tc in tool_calls:
        yield {
            "type": "tool",
            "name": tc.name,
            "args": tc.args,
            "result_summary": tc.result_summary,
            "rag_meta": tc.rag_meta,
            "denied": tc.denied,
        }
    async for token in emit_text_tokens(reply, chunk_size=2, delay_seconds=0.03):
        yield token
    yield {
        "type": "done",
        "session_id": session_id,
        "scene": "teller",
        "mode": "mock",
        "guard_passed": True,
        "guard_notes": "",
        "citations": citations,
        "tool_calls": [tc.model_dump() for tc in tool_calls],
        "reply": reply,
    }


async def astream_teller_turn(
    message: str, session_id: str
) -> AsyncIterator[Dict[str, Any]]:
    if settings.use_mock_agent:
        async for event in _astream_mock_turn(message, session_id):
            yield event
    else:
        async for event in _astream_llm_turn(message, session_id):
            yield event


def run_llm_turn(message: str, session_id: str) -> Tuple[str, List[ToolCallRecord], List[dict]]:
    agent = _get_llm_agent()
    full_history = get_history(session_id)
    history = prepare_llm_messages(full_history)
    prior_len = len(history)
    user_msg = HumanMessage(content=message)
    config = build_run_config(
        session_id, scene="teller", thread_id=f"teller-{session_id}"
    )
    result = agent.invoke({"messages": history + [user_msg]}, config=config)
    messages = result.get("messages", [])
    delta = messages[prior_len:]
    save_history(session_id, list(full_history) + list(delta))

    turn_messages = messages[prior_len:]
    reply = _extract_reply(turn_messages)
    tool_calls, citations = _extract_tool_calls(messages, since_index=prior_len)
    if TELLER_DISCLAIMER not in reply:
        reply = reply.rstrip() + f"\n\n{TELLER_DISCLAIMER}"
    return reply, tool_calls, citations


def run_teller_turn(message: str, session_id: str) -> Dict[str, Any]:
    if settings.use_mock_agent:
        reply, tool_calls, citations = run_mock_turn(message, session_id)
        append_turn_history(session_id, message, reply)
        mode = "mock"
    else:
        reply, tool_calls, citations = run_llm_turn(message, session_id)
        mode = "llm"
    return {
        "reply": reply,
        "tool_calls": tool_calls,
        "guard_passed": True,
        "guard_notes": "",
        "mode": mode,
        "citations": citations,
        "handoff": False,
    }
