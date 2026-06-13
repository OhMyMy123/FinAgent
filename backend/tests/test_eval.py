"""Golden Eval — Mock Agent 回归测试（Harness Sensor 层）

运行: cd backend && pytest tests/ -v
"""

import pytest

from app.agent import run_agent
from app.session_store import clear_session


@pytest.fixture(autouse=True)
def _clean_sessions():
    yield
    clear_session("eval-session")
    clear_session("eval-multiturn")


MOCK_CASES = [
    {
        "id": "bill_current_month",
        "message": "我这月信用卡账单多少？",
        "expect_tools": ["get_bill_summary"],
        "expect_in_reply": ["8520"],
    },
    {
        "id": "bill_explicit_month",
        "message": "查一下2026-05账单",
        "expect_tools": ["get_bill_summary"],
        "expect_in_reply": ["8520.35", "8520"],
    },
    {
        "id": "due_date",
        "message": "2026年5月还款日是哪天",
        "expect_tools": ["get_bill_summary"],
        "expect_in_reply": ["06-15", "6月15"],
    },
    {
        "id": "large_tx",
        "message": "2026-05有哪些大额消费",
        "expect_tools": ["list_transactions"],
        "expect_in_reply": ["3999", "京东"],
    },
    {
        "id": "top_spending",
        "message": "2026年5月金额最大的消费",
        "expect_tools": ["list_transactions"],
        "expect_in_reply": ["3999"],
    },
    {
        "id": "foreign_tx",
        "message": "2026-05有没有境外消费",
        "expect_tools": ["list_transactions"],
        "expect_in_reply": ["98", "Amazon", "境外"],
    },
    {
        "id": "missing_month",
        "message": "查2026-03账单",
        "expect_tools": ["get_bill_summary"],
        "expect_in_reply": ["未找到"],
    },
]


def _apply_mock_mode(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("MOCK_AGENT", "true")
    import app.agents.credit_card as cc_mod
    import app.agents.teller as teller_mod
    import app.config as config_mod

    s = config_mod.Settings()
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    monkeypatch.setattr(cc_mod, "settings", s, raising=False)
    monkeypatch.setattr(teller_mod, "settings", s, raising=False)
    cc_mod._get_llm_agent.cache_clear()
    teller_mod._get_llm_agent.cache_clear()


@pytest.mark.parametrize("case", MOCK_CASES, ids=[c["id"] for c in MOCK_CASES])
def test_mock_agent_golden(case, monkeypatch):
    _apply_mock_mode(monkeypatch)

    result = run_agent(case["message"], session_id="eval-session")
    assert result["mode"] == "mock"
    assert result["guard_passed"] is True

    tool_names = [t.name for t in result["tool_calls"]]
    for expected in case["expect_tools"]:
        assert expected in tool_names, f"期望 Tool {expected}，实际 {tool_names}"

    reply_lower = result["reply"].lower()
    assert any(k.lower() in reply_lower for k in case["expect_in_reply"]), result["reply"]


def test_multiturn_referential_month(monkeypatch):
    """多轮：先查账单，再问「里面最大消费」应走 list_transactions 且带 3999。"""
    _apply_mock_mode(monkeypatch)

    sid = "eval-multiturn"
    run_agent("查2026-05账单", session_id=sid)
    result = run_agent("里面最大的几笔消费是什么？", session_id=sid)

    assert result["mode"] == "mock"
    tool_names = [t.name for t in result["tool_calls"]]
    assert "list_transactions" in tool_names
    assert "3999" in result["reply"] or "京东" in result["reply"]


def test_guard_blocks_hallucinated_amount():
    from app.guard import ToolFact, validate_reply

    facts = [
        ToolFact(
            name="get_bill_summary",
            args={"month": "2026-05"},
            raw_json='{"total_amount": 8520.35}',
            data={"total_amount": 8520.35, "min_payment": 852.04, "due_date": "2026-06-15",
                  "credit_limit": 50000, "used_limit": 23450, "user_name": "张先生", "card_last4": "6688", "month": "2026-05"},
        )
    ]
    bad_reply = "您的账单总额是 10000 元。以上信息仅供参考，具体以账单为准。"
    result = validate_reply(bad_reply, facts)
    assert result.passed is False
    assert "8520" in result.reply


def test_guard_foreign_intent_safe_reply():
    from app.guard import ToolFact, format_safe_reply

    facts = [
        ToolFact(
            name="list_transactions",
            args={"month": "2026-05", "merchant_keyword": "境外"},
            raw_json='{"month":"2026-05","transactions":[{"date":"2026-05-12","merchant":"境外-Amazon","amount":98.0}]}',
            data={
                "month": "2026-05",
                "transactions": [{"date": "2026-05-12", "merchant": "境外-Amazon", "amount": 98.0}],
            },
        )
    ]
    reply = format_safe_reply(facts, "那笔境外交易多少钱？")
    assert "98" in reply
    assert "Amazon" in reply or "境外" in reply


def test_multiturn_foreign_referential(monkeypatch):
    """多轮：先查账单，再问境外交易金额。"""
    _apply_mock_mode(monkeypatch)

    sid = "eval-multiturn-foreign"
    run_agent("查2026-05账单", session_id=sid)
    result = run_agent("那笔境外交易多少钱？", session_id=sid)

    assert result["mode"] == "mock"
    assert "98" in result["reply"]
    tool_names = [t.name for t in result["tool_calls"]]
    assert "list_transactions" in tool_names
    clear_session(sid)


def test_teller_rag_mock(monkeypatch):
    _apply_mock_mode(monkeypatch)
    result = run_agent("大额取款需要预约吗？", session_id="eval-teller", scene="teller")
    assert result["scene"] == "teller"
    assert "search_teller_knowledge" in [t.name for t in result["tool_calls"]]
    assert "5 万" in result["reply"] or "5万" in result["reply"]
    assert result.get("citations")
    clear_session("eval-teller")


def test_auto_route_to_teller(monkeypatch):
    _apply_mock_mode(monkeypatch)
    result = run_agent("柜员办理信用卡挂失要什么材料？", session_id="eval-route")
    assert result["scene"] == "teller"
    assert "挂失" in result["reply"]
    clear_session("eval-route")


def test_auto_route_to_credit_card(monkeypatch):
    _apply_mock_mode(monkeypatch)
    result = run_agent("查2026-05账单", session_id="eval-route-cc")
    assert result["scene"] == "credit_card"
    assert "8520" in result["reply"]
    clear_session("eval-route-cc")
