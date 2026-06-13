"""信用卡 C 端 Agent（V0.5 Harness + V1 子 Agent）"""

import json
import re
from functools import lru_cache
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_openai import ChatOpenAI

from app.config import settings
from app.guard import ToolFact, build_facts, extract_month_from_facts, validate_reply
from app.schemas import ToolCallRecord
from app.session_store import append_turn_history, get_history, get_last_month, save_history, set_last_month
from app.tools.bill import get_bill_summary, list_transactions
from app.tracing import get_langchain_callbacks
from app.streaming import emit_guard_replace, emit_text_tokens, message_chunk_text

DEFAULT_MONTH = "2026-05"

SYSTEM_PROMPT = """你是 FinAgent 信用卡智能助手，服务于银行信用卡客户。

当前系统默认账单月为 {default_month}（用户说「本月/这月」即指该月）。

工具使用规则（必须遵守）：
1. 查账单总额、还款日、额度 → 调用 get_bill_summary
2. 查消费明细、大额/最大消费 → 调用 list_transactions（大额可设 min_amount=1000）
3. 查境外/Amazon 消费 → 调用 list_transactions，并设 merchant_keyword="境外"
4. 涉及数值必须先调用工具，禁止编造
5. 用户已在上文明确过的月份，后续追问不得再索要月份
6. 若工具返回 error，如实告知并建议联系人工客服
7. 回答简洁专业，中文；只回答用户当前问题
8. 末尾必须加：「以上信息仅供参考，具体以账单为准。」
""".format(default_month=DEFAULT_MONTH)


def _build_tools():
    from langchain_core.tools import StructuredTool
    from pydantic import BaseModel, Field

    class BillSummaryInput(BaseModel):
        month: str = Field(description="账单月份，格式 YYYY-MM")

    class TransactionListInput(BaseModel):
        month: str = Field(description="账单月份，格式 YYYY-MM")
        min_amount: float = Field(default=0)
        limit: int = Field(default=10)
        merchant_keyword: str = Field(default="", description="查境外消费填「境外」")

    def bill_summary(month: str) -> str:
        return json.dumps(get_bill_summary(month), ensure_ascii=False)

    def transactions(
        month: str, min_amount: float = 0, limit: int = 10, merchant_keyword: str = ""
    ) -> str:
        return json.dumps(
            list_transactions(month, min_amount, limit, merchant_keyword),
            ensure_ascii=False,
        )

    return [
        StructuredTool.from_function(
            func=bill_summary,
            name="get_bill_summary",
            description="查询指定月份信用卡账单概览",
            args_schema=BillSummaryInput,
        ),
        StructuredTool.from_function(
            func=transactions,
            name="list_transactions",
            description="查询交易明细；境外用 merchant_keyword=境外",
            args_schema=TransactionListInput,
        ),
    ]


def summarize_tool_result(name: str, result: str) -> str:
    try:
        data = json.loads(result)
    except json.JSONDecodeError:
        return result[:200]
    if name == "get_bill_summary" and "total_amount" in data:
        return f"{data.get('month')} 账单 {data['total_amount']} 元，还款日 {data.get('due_date')}"
    if name == "list_transactions":
        return f"共 {data.get('count', 0)} 笔交易"
    if "error" in data:
        return data["error"]
    return result[:200]


def extract_tool_calls_from_messages(
    messages: list, since_index: int = 0
) -> Tuple[List[ToolCallRecord], List[ToolFact]]:
    tool_results: Dict[str, str] = {}
    slice_msgs = messages[since_index:]
    for msg in slice_msgs:
        if isinstance(msg, ToolMessage):
            tool_results[msg.tool_call_id] = str(msg.content)

    records: List[ToolCallRecord] = []
    facts: List[ToolFact] = []
    for msg in slice_msgs:
        if not isinstance(msg, AIMessage) or not msg.tool_calls:
            continue
        for tc in msg.tool_calls:
            name = tc.get("name", "")
            args = tc.get("args", {})
            if not isinstance(args, dict):
                args = {"input": args}
            raw = tool_results.get(tc.get("id", ""), "")
            records.append(
                ToolCallRecord(
                    name=name,
                    args=args,
                    result_summary=summarize_tool_result(name, raw),
                )
            )
            if raw:
                facts.append(build_facts(name, args, raw))
    return records, facts


def extract_reply(messages: list) -> str:
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and msg.content and not msg.tool_calls:
            content = msg.content
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                parts = [block.get("text", "") for block in content if isinstance(block, dict)]
                return "".join(parts)
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and msg.content:
            content = msg.content
            return content if isinstance(content, str) else str(content)
    return "抱歉，我暂时无法回答您的问题，请稍后再试。"


@lru_cache(maxsize=1)
def _get_llm_agent():
    llm = ChatOpenAI(
        model=settings.openai_model,
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
        temperature=0.2,
    )
    return create_agent(
        model=llm,
        tools=_build_tools(),
        system_prompt=SYSTEM_PROMPT,
    )


async def _astream_llm_turn(
    message: str, session_id: str
) -> AsyncIterator[Dict[str, Any]]:
    agent = _get_llm_agent()
    history = get_history(session_id)
    prior_len = len(history)
    user_msg = HumanMessage(content=message)
    callbacks = get_langchain_callbacks(session_id, scene="credit_card")
    config = {"configurable": {"thread_id": session_id}, "callbacks": callbacks}

    streamed_parts: List[str] = []
    seen_tool_ids: set[str] = set()
    final_messages: List = list(history) + [user_msg]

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
                streamed_parts.append(text)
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
            yield {
                "type": "tool",
                "name": tool_name,
                "args": args,
                "result_summary": summarize_tool_result(tool_name, str(output)),
            }
        elif kind == "on_chain_end":
            output = event.get("data", {}).get("output")
            if isinstance(output, dict) and output.get("messages"):
                final_messages = output["messages"]

    save_history(session_id, final_messages)
    tool_calls, facts = extract_tool_calls_from_messages(final_messages, since_index=prior_len)
    month = extract_month_from_facts(facts)
    if month:
        set_last_month(session_id, month)

    raw_reply = extract_reply(final_messages[prior_len:])
    streamed_reply = "".join(streamed_parts)
    reply_for_guard = raw_reply or streamed_reply
    validation = validate_reply(reply_for_guard, facts, message)

    if validation.reply != streamed_reply and streamed_reply:
        async for ev in emit_guard_replace(streamed_reply, validation.reply):
            yield ev

    yield {
        "type": "done",
        "session_id": session_id,
        "scene": "credit_card",
        "mode": "llm",
        "guard_passed": validation.passed,
        "guard_notes": validation.notes,
        "citations": [],
        "tool_calls": [tc.model_dump() for tc in tool_calls],
        "reply": validation.reply,
        "handoff": False,
    }


async def _astream_mock_turn(
    message: str, session_id: str
) -> AsyncIterator[Dict[str, Any]]:
    reply, tool_calls, guard_passed, guard_notes = run_mock_turn(message, session_id)
    for tc in tool_calls:
        yield {
            "type": "tool",
            "name": tc.name,
            "args": tc.args,
            "result_summary": tc.result_summary,
        }
    async for token in emit_text_tokens(reply, chunk_size=2, delay_seconds=0.03):
        yield token
    yield {
        "type": "done",
        "session_id": session_id,
        "scene": "credit_card",
        "mode": "mock",
        "guard_passed": guard_passed,
        "guard_notes": guard_notes,
        "citations": [],
        "tool_calls": [tc.model_dump() for tc in tool_calls],
        "reply": reply,
        "handoff": False,
    }


async def astream_credit_card_turn(
    message: str, session_id: str
) -> AsyncIterator[Dict[str, Any]]:
    if settings.use_mock_agent:
        async for event in _astream_mock_turn(message, session_id):
            yield event
    else:
        async for event in _astream_llm_turn(message, session_id):
            yield event


def run_llm_turn(message: str, session_id: str) -> Tuple[str, List[ToolCallRecord], bool, str]:
    agent = _get_llm_agent()
    history = get_history(session_id)
    prior_len = len(history)
    user_msg = HumanMessage(content=message)
    callbacks = get_langchain_callbacks(session_id, scene="credit_card")
    config = {"configurable": {"thread_id": session_id}, "callbacks": callbacks}
    result = agent.invoke({"messages": history + [user_msg]}, config=config)
    messages = result.get("messages", [])
    save_history(session_id, messages)

    turn_messages = messages[prior_len:]
    reply = extract_reply(turn_messages)
    tool_calls, facts = extract_tool_calls_from_messages(messages, since_index=prior_len)

    month = extract_month_from_facts(facts)
    if month:
        set_last_month(session_id, month)

    validation = validate_reply(reply, facts, message)
    return validation.reply, tool_calls, validation.passed, validation.notes


def _extract_explicit_month(text: str) -> Optional[str]:
    m = re.search(r"20\d{2}[-/年](\d{1,2})", text)
    if m:
        year = re.search(r"(20\d{2})", text)
        y = year.group(1) if year else "2026"
        return f"{y}-{int(m.group(1)):02d}"
    if re.search(r"(?<!\d)5月|五月份", text):
        return "2026-05"
    if re.search(r"(?<!\d)4月|四月份", text):
        return "2026-04"
    return None


def _is_referential(text: str) -> bool:
    keys = ["里面", "其中", "最大", "最小", "那笔", "这笔", "继续", "还有", "明细", "境外"]
    return any(k in text for k in keys)


def _wants_transactions(text: str) -> bool:
    keys = ["大额", "消费", "交易", "买了", "明细", "最大", "排行", "哪些笔", "top", "境外", "amazon"]
    return any(k.lower() in text.lower() for k in keys)


def _resolve_month(text: str, session_id: str) -> str:
    explicit = _extract_explicit_month(text)
    if explicit:
        return explicit
    if "上月" in text or "上个月" in text:
        return "2026-04"
    if any(k in text for k in ["这月", "本月", "这个月"]):
        return DEFAULT_MONTH
    if _is_referential(text):
        last = get_last_month(session_id)
        if last:
            return last
    return DEFAULT_MONTH


def run_mock_turn(message: str, session_id: str) -> Tuple[str, List[ToolCallRecord], bool, str]:
    month = _resolve_month(message, session_id)
    set_last_month(session_id, month)
    tool_calls: List[ToolCallRecord] = []
    facts: List[ToolFact] = []

    if _wants_transactions(message):
        min_amt = 1000.0 if "大额" in message and "境外" not in message else 0
        kw = "境外" if "境外" in message or "amazon" in message.lower() else ""
        result = list_transactions(month, min_amt, 10, kw)
        raw = json.dumps(result, ensure_ascii=False)
        facts.append(
            build_facts(
                "list_transactions",
                {"month": month, "min_amount": min_amt, "merchant_keyword": kw},
                raw,
            )
        )
        tool_calls.append(
            ToolCallRecord(
                name="list_transactions",
                args={"month": month, "min_amount": min_amt, "merchant_keyword": kw},
                result_summary=summarize_tool_result("list_transactions", raw),
            )
        )
        data = json.loads(raw)
        txs = data["transactions"][:5]
        if kw == "境外" and txs:
            t = txs[0]
            reply = (
                f"{month} 境外消费：{t['date']} {t['merchant']} {t['amount']:.2f} 元。\n\n"
                "以上信息仅供参考，具体以账单为准。"
            )
            return reply, tool_calls, True, "Mock 直接生成，数值来自 Tool"
        lines = [f"- {t['date']} {t['merchant']} {t['amount']:.2f} 元" for t in txs]
        label = "境外" if kw else ("大额" if min_amt else "全部")
        tx_text = "\n".join(lines) if lines else "暂无符合条件的交易"
        reply = (
            f"为您查询到 {month} 的交易明细（{label}）：\n{tx_text}\n\n"
            "以上信息仅供参考，具体以账单为准。"
        )
        return reply, tool_calls, True, "Mock 直接生成，数值来自 Tool"

    raw = json.dumps(get_bill_summary(month), ensure_ascii=False)
    facts.append(build_facts("get_bill_summary", {"month": month}, raw))
    tool_calls.append(
        ToolCallRecord(
            name="get_bill_summary",
            args={"month": month},
            result_summary=summarize_tool_result("get_bill_summary", raw),
        )
    )
    data = json.loads(raw)
    if "error" in data:
        reply = f"抱歉，{data['error']}。以上信息仅供参考，具体以账单为准。"
        return reply, tool_calls, True, "Mock 错误提示"

    reply = (
        f"{data['user_name']}，您尾号 {data['card_last4']} 的信用卡 {month} 账单如下：\n"
        f"- 账单总额：{data['total_amount']:.2f} 元\n"
        f"- 最低还款：{data['min_payment']:.2f} 元\n"
        f"- 还款日：{data['due_date']}\n"
        f"- 信用额度：{data['credit_limit']:.2f} 元，已用 {data['used_limit']:.2f} 元\n\n"
        "以上信息仅供参考，具体以账单为准。"
    )
    return reply, tool_calls, True, "Mock 直接生成，数值来自 Tool"


def run_credit_card_turn(
    message: str, session_id: str
) -> Dict[str, Any]:
    if settings.use_mock_agent:
        reply, tool_calls, guard_passed, guard_notes = run_mock_turn(message, session_id)
        append_turn_history(session_id, message, reply)
        mode = "mock"
    else:
        reply, tool_calls, guard_passed, guard_notes = run_llm_turn(message, session_id)
        mode = "llm"
    return {
        "reply": reply,
        "tool_calls": tool_calls,
        "guard_passed": guard_passed,
        "guard_notes": guard_notes,
        "mode": mode,
        "citations": [],
        "handoff": False,
    }
