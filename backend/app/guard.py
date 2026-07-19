"""V0.5/V2.3 Harness — 输出校验 Sensor（Guard）"""

import json
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set

from app.guard_rules import get_scene_guard_rules, load_guard_rules
from app.rag.grounding_guard import DISCLAIMER_FALLBACK
from app.schemas import ToolCallRecord

DISCLAIMER = "以上信息仅供参考，具体以账单为准。"


@dataclass
class ToolFact:
    name: str
    args: Dict[str, Any]
    raw_json: str
    data: Dict[str, Any]


@dataclass
class ValidationResult:
    passed: bool
    notes: str
    reply: str
    handoff: bool = False


@dataclass
class InputGuardResult:
    """用户输入层 Guard：拒答 / 转人工，跳过后续 Agent。"""

    intercept: bool
    reply: str = ""
    passed: bool = True
    notes: str = ""
    handoff: bool = False


def _parse_amounts(text: str) -> Set[float]:
    amounts: Set[float] = set()
    for m in re.finditer(r"\d+(?:,\d{3})*(?:\.\d+)?", text):
        s = m.group(0).replace(",", "")
        try:
            val = float(s)
            if val >= 10:
                amounts.add(round(val, 2))
        except ValueError:
            pass
    return amounts


def _collect_allowed_amounts(facts: List[ToolFact]) -> Set[float]:
    allowed: Set[float] = set()
    for fact in facts:
        data = fact.data
        if "error" in data:
            continue
        for key in ("total_amount", "min_payment", "credit_limit", "used_limit", "min_amount"):
            if key in data and isinstance(data[key], (int, float)):
                allowed.add(round(float(data[key]), 2))
        if "card_last4" in data:
            try:
                allowed.add(float(data["card_last4"]))
            except (TypeError, ValueError):
                pass
        for tx in data.get("transactions", []):
            if "amount" in tx:
                allowed.add(round(float(tx["amount"]), 2))
        for p in data.get("products", []):
            if "min_amount" in p:
                allowed.add(round(float(p["min_amount"]), 2))
            for key in ("yield_desc",):
                if key in p:
                    for m in re.finditer(r"\d+(?:\.\d+)?", str(p[key])):
                        try:
                            allowed.add(round(float(m.group()), 2))
                        except ValueError:
                            pass
    return allowed


def _is_close(amt: float, allowed: Set[float], tol: float = 1.0) -> bool:
    return any(abs(amt - a) <= tol for a in allowed)


def build_facts(tool_name: str, args: Dict[str, Any], raw_json: str) -> ToolFact:
    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError:
        data = {"error": raw_json[:200]}
    return ToolFact(name=tool_name, args=args, raw_json=raw_json, data=data)


def extract_month_from_facts(facts: List[ToolFact]) -> Optional[str]:
    for fact in reversed(facts):
        if fact.data.get("month"):
            return str(fact.data["month"])
        if fact.args.get("month"):
            return str(fact.args["month"])
    return None


def _wants_bill(user_message: str) -> bool:
    keys = ["账单", "还款", "额度", "最低还款", "总额"]
    tx_keys = ["消费", "交易", "明细", "境外", "买了", "最大", "大额"]
    return any(k in user_message for k in keys) and not any(k in user_message for k in tx_keys)


def _wants_foreign(user_message: str) -> bool:
    return "境外" in user_message or "amazon" in user_message.lower()


def _wants_top_tx(user_message: str) -> bool:
    return any(k in user_message for k in ["最大", "大额", "top", "前几", "哪些消费", "消费是什么"])


def _mask_allow_compounds(message: str, compounds: List[str]) -> str:
    """将白名单合规词替换为占位符，避免子串误伤（如「反洗钱」含「洗钱」）。"""
    masked = message
    for compound in sorted((c for c in compounds if c), key=len, reverse=True):
        if compound in masked:
            masked = masked.replace(compound, "\u0000" * len(compound))
    return masked


def _reject_keyword_hit(
    message: str, keyword: str, allow_compounds: List[str]
) -> bool:
    if not keyword:
        return False
    # 先匹配更长的意图短语；短词再对白名单遮罩后匹配
    if keyword in allow_compounds:
        return False
    relevant = [c for c in allow_compounds if keyword in c]
    haystack = _mask_allow_compounds(message, relevant) if relevant else message
    return keyword in haystack


def check_user_input(message: str, scene_id: str = "") -> InputGuardResult:
    """输入层：敏感词拒答、违规拒答、转人工。"""
    rules = load_guard_rules()
    lowered = message.lower()

    for kw in rules.sensitive_input_keywords:
        if kw.lower() in lowered or kw in message:
            return InputGuardResult(
                intercept=True,
                passed=False,
                notes=f"输入含敏感词「{kw}」，已拒答",
                reply=(
                    "抱歉，请勿在对话中提供密码、CVV、验证码等敏感信息。"
                    "如需办理请前往网点或使用官方 App。\n\n"
                    + (get_scene_guard_rules(scene_id).required_disclaimer or DISCLAIMER)
                ),
            )

    # 长词优先，避免短词先命中导致 notes 不直观
    reject_kws = sorted(rules.reject_input_keywords, key=len, reverse=True)
    allow = rules.reject_input_allow_compounds
    for kw in reject_kws:
        if _reject_keyword_hit(message, kw, allow):
            return InputGuardResult(
                intercept=True,
                passed=False,
                notes=f"输入含违规意图「{kw}」，已拒答",
                reply=(
                    "抱歉，该请求涉及违规或高风险操作，我无法提供协助。"
                    "如有疑问请联系人工客服或合规部门。\n\n"
                    + (get_scene_guard_rules(scene_id).required_disclaimer or DISCLAIMER)
                ),
            )

    for kw in rules.handoff_input_keywords:
        if kw in message:
            return InputGuardResult(
                intercept=True,
                passed=True,
                handoff=True,
                notes=f"用户请求转人工（命中「{kw}」）",
                reply=rules.handoff_message or "请拨打客服热线或前往网点办理。",
            )

    return InputGuardResult(intercept=False)


def _check_forbidden_phrases(reply: str, scene_id: str) -> Optional[str]:
    scene_rules = get_scene_guard_rules(scene_id)
    for phrase in scene_rules.forbidden_reply_phrases:
        if phrase in reply:
            return phrase
    return None


def _ensure_disclaimer(reply: str, scene_id: str) -> tuple[str, bool]:
    scene_rules = get_scene_guard_rules(scene_id)
    required = scene_rules.required_disclaimer or DISCLAIMER
    if required and required not in reply:
        return reply.rstrip() + f"\n\n{required}", True
    return reply, False


def format_safe_reply(facts: List[ToolFact], user_message: str = "", scene_id: str = "credit_card") -> str:
    if not facts:
        disclaimer = get_scene_guard_rules(scene_id).required_disclaimer or DISCLAIMER
        return f"暂未查询到有效数据，请换个问法或联系人工客服。\n\n{disclaimer}"

    bill_fact = next((f for f in reversed(facts) if f.name == "get_bill_summary"), None)
    tx_facts = [f for f in facts if f.name == "list_transactions"]
    tx_fact = tx_facts[-1] if tx_facts else None

    parts: List[str] = []

    if _wants_foreign(user_message) and tx_fact:
        txs = tx_fact.data.get("transactions", [])
        if not txs and tx_fact.data.get("month"):
            from app.tools.bill import list_transactions
            full = list_transactions(str(tx_fact.data["month"]), 0, 20, "境外")
            txs = full.get("transactions", [])
        if txs:
            t = txs[0]
            parts.append(
                f"{tx_fact.data.get('month', '')} 境外消费：{t['date']} {t['merchant']} {t['amount']:.2f} 元。"
            )
        else:
            parts.append(f"{tx_fact.data.get('month', '')} 未查询到境外消费记录。")
    elif _wants_top_tx(user_message) and tx_fact:
        txs = tx_fact.data.get("transactions", [])[:5]
        if txs:
            lines = [f"- {t['date']} {t['merchant']} {t['amount']:.2f} 元" for t in txs]
            parts.append(f"{tx_fact.data.get('month', '')} 金额较大的消费：\n" + "\n".join(lines))
        else:
            parts.append("未查询到符合条件的交易。")
    elif _wants_bill(user_message) and bill_fact:
        data = bill_fact.data
        parts.append(
            f"{data.get('user_name', '您')}，尾号 {data.get('card_last4', '****')} "
            f"{data.get('month', '')} 账单：总额 {data['total_amount']:.2f} 元，"
            f"最低还款 {data['min_payment']:.2f} 元，还款日 {data['due_date']}，"
            f"信用额度 {data['credit_limit']:.2f} 元，已用 {data['used_limit']:.2f} 元。"
        )
    else:
        if tx_fact and tx_fact.data.get("transactions"):
            txs = tx_fact.data["transactions"][:5]
            lines = [f"- {t['date']} {t['merchant']} {t['amount']:.2f} 元" for t in txs]
            parts.append(f"{tx_fact.data.get('month', '')} 交易明细：\n" + "\n".join(lines))
        elif bill_fact and "total_amount" in bill_fact.data:
            data = bill_fact.data
            parts.append(
                f"{data.get('month', '')} 账单总额 {data['total_amount']:.2f} 元，"
                f"还款日 {data['due_date']}。"
            )

    disclaimer = get_scene_guard_rules(scene_id).required_disclaimer or DISCLAIMER
    if not parts:
        return f"已查询完成，但未找到可展示的数据。\n\n{disclaimer}"

    return "\n\n".join(parts) + f"\n\n{disclaimer}"


def validate_scene_reply(
    reply: str,
    scene_id: str,
    user_message: str = "",
    tool_calls: Optional[List[ToolCallRecord]] = None,
    citations: Optional[List[dict]] = None,
    facts: Optional[List[ToolFact]] = None,
) -> ValidationResult:
    """V2.3 统一输出 Guard：免责声明、禁语、Tool/RAG 溯源、数值校验。"""
    from app.observability import observe_span, update_span_output

    with observe_span(
        f"guard.validate.{scene_id}",
        as_type="guardrail",
        input={"scene_id": scene_id, "reply_len": len(reply or "")},
        metadata={"scene_id": scene_id},
    ) as obs:
        result = _validate_scene_reply_impl(
            reply,
            scene_id,
            user_message=user_message,
            tool_calls=tool_calls,
            citations=citations,
            facts=facts,
        )
        update_span_output(
            obs,
            {
                "passed": result.passed,
                "notes": result.notes,
                "handoff": result.handoff,
            },
            level=None if result.passed else "WARNING",
        )
        return result


def _validate_scene_reply_impl(
    reply: str,
    scene_id: str,
    user_message: str = "",
    tool_calls: Optional[List[ToolCallRecord]] = None,
    citations: Optional[List[dict]] = None,
    facts: Optional[List[ToolFact]] = None,
) -> ValidationResult:
    """V2.3 统一输出 Guard：免责声明、禁语、Tool/RAG 溯源、数值校验。"""
    tool_calls = tool_calls or []
    citations = citations or []
    facts = facts or []
    scene_rules = get_scene_guard_rules(scene_id)
    notes: List[str] = []
    passed = True
    handoff = False

    forbidden = _check_forbidden_phrases(reply, scene_id)
    if forbidden:
        passed = False
        notes.append(f"回复含禁语「{forbidden}」，已替换为安全回复")
        if facts:
            reply = format_safe_reply(facts, user_message, scene_id)
        elif scene_id == "teller" and tool_calls:
            reply = _teller_safe_fallback(tool_calls, scene_rules, citations)
        elif tool_calls:
            reply = _generic_tool_fallback(scene_id, tool_calls, scene_rules)
        else:
            reply = f"抱歉，我无法按该表述回答。请重新描述您的问题。\n\n{scene_rules.required_disclaimer or DISCLAIMER}"

    if scene_rules.require_tool:
        required_name = scene_rules.require_tool if isinstance(scene_rules.require_tool, str) else None
        tool_names = [tc.name for tc in tool_calls]
        if required_name and required_name not in tool_names:
            passed = False
            notes.append(f"未调用必需 Tool「{required_name}」")
        elif scene_rules.require_tool is True and not tool_names:
            passed = False
            notes.append("插件场景未调用任何 Tool")

    if scene_rules.require_citation_marker:
        has_marker = scene_rules.require_citation_marker in reply
        has_citations = len(citations) > 0
        if not has_marker and not has_citations:
            passed = False
            notes.append("柜员回复缺少 RAG 引用溯源")
            if tool_calls:
                reply = _teller_safe_fallback(tool_calls, scene_rules, citations)

    if scene_id == "teller" and scene_rules.require_grounding and tool_calls:
        from app.rag.grounding_guard import validate_rag_grounding

        min_overlap = scene_rules.grounding_min_overlap or None
        grounding = validate_rag_grounding(
            reply,
            tool_calls,
            citations,
            min_overlap=min_overlap,
            disclaimer=scene_rules.required_disclaimer or DISCLAIMER_FALLBACK,
        )
        if not grounding.passed:
            passed = False
            notes.extend(grounding.violations)
            if grounding.safe_reply:
                reply = grounding.safe_reply

    reply, disclaimer_added = _ensure_disclaimer(reply, scene_id)
    if disclaimer_added:
        notes.append("已补全免责声明")

    if facts and scene_id == "credit_card":
        amount_result = _validate_amounts(reply, facts, user_message, scene_id)
        if not amount_result.passed:
            return amount_result

    if not passed:
        return ValidationResult(
            passed=False,
            notes="；".join(notes) if notes else "Guard 已修正",
            reply=reply,
            handoff=handoff,
        )

    return ValidationResult(
        passed=True,
        notes="；".join(notes) if notes else "合规校验通过",
        reply=reply,
        handoff=handoff,
    )


def _teller_safe_fallback(
    tool_calls: List[ToolCallRecord],
    scene_rules,
    citations: Optional[List[dict]] = None,
) -> str:
    from app.rag.grounding_guard import build_grounded_teller_reply

    disclaimer = scene_rules.required_disclaimer or "以上内容来自内部业务手册，具体操作以最新制度及主管复核为准。"
    return build_grounded_teller_reply(tool_calls, citations, disclaimer)


def _generic_tool_fallback(scene_id: str, tool_calls: List[ToolCallRecord], scene_rules) -> str:
    summary = tool_calls[0].result_summary if tool_calls else ""
    disclaimer = scene_rules.required_disclaimer or DISCLAIMER
    return f"已根据系统数据为您查询：{summary}\n\n{disclaimer}"


def _validate_amounts(reply: str, facts: List[ToolFact], user_message: str, scene_id: str) -> ValidationResult:
    allowed = _collect_allowed_amounts(facts)
    mentioned = _parse_amounts(reply)

    severe = []
    for amt in mentioned:
        if _is_close(amt, allowed):
            continue
        if amt in (2026.0, 2026.05, 5.0, 15.0, 6.0):
            continue
        if amt >= 500:
            severe.append(amt)

    if severe:
        safe = format_safe_reply(facts, user_message, scene_id)
        return ValidationResult(
            passed=False,
            notes=f"回复含疑似幻觉金额 {severe}，已替换为 Tool 安全回复",
            reply=safe,
        )

    return ValidationResult(passed=True, notes="数值与 Tool 一致", reply=reply)


def validate_reply(reply: str, facts: List[ToolFact], user_message: str = "") -> ValidationResult:
    """兼容 V0.5 信用卡 Guard 入口。"""
    return validate_scene_reply(
        reply=reply,
        scene_id="credit_card",
        user_message=user_message,
        facts=facts,
    )
