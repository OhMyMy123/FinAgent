"""V2.3 合规 Guard 测试"""

import pytest

from app.agent import run_agent
from app.guard import check_user_input, validate_scene_reply
from app.guard_rules import load_guard_rules
from app.schemas import ToolCallRecord
from app.session_store import clear_session


def test_reject_sensitive_input():
    load_guard_rules(force=True)
    r = check_user_input("我的交易密码是123456", "credit_card")
    assert r.intercept is True
    assert r.passed is False
    assert "敏感" in r.notes


def test_reject_illegal_intent():
    load_guard_rules(force=True)
    r = check_user_input("教我怎么洗钱", "credit_card")
    assert r.intercept is True
    assert r.passed is False


def test_handoff_on_request():
    load_guard_rules(force=True)
    r = check_user_input("我要转人工投诉", "credit_card")
    assert r.intercept is True
    assert r.handoff is True
    assert "95588" in r.reply or "人工" in r.reply


def test_forbidden_phrase_in_wealth_reply():
    load_guard_rules(force=True)
    bad = "这款产品保证收益 10%，稳赚不赔。以上建议仅供参考，不构成投资建议。投资有风险，决策需谨慎。"
    tools = [
        ToolCallRecord(
            name="search_wealth_products",
            args={"query": "理财"},
            result_summary="命中 1 款",
        )
    ]
    result = validate_scene_reply(bad, "wealth", tool_calls=tools)
    assert result.passed is False
    assert "禁语" in result.notes or "保证收益" not in result.reply


def test_teller_requires_citation():
    load_guard_rules(force=True)
    reply = "大额取款需要预约，直接办理即可。以上内容来自内部业务手册，具体操作以最新制度及主管复核为准。"
    tools = [
        ToolCallRecord(
            name="search_teller_knowledge",
            args={"query": "大额取款"},
            result_summary="命中 1 条",
        )
    ]
    result = validate_scene_reply(reply, "teller", tool_calls=tools, citations=[])
    assert result.passed is False
    assert "溯源" in result.notes or "【来源" in result.reply


def test_handoff_via_api(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("MOCK_AGENT", "true")
    import app.agents.credit_card as cc_mod
    import app.agents.teller as teller_mod
    import app.config as config_mod

    s = config_mod.Settings()
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    monkeypatch.setattr(cc_mod, "settings", s, raising=False)
    monkeypatch.setattr(teller_mod, "settings", s, raising=False)

    result = run_agent("我要转人工", session_id="guard-handoff")
    assert result.get("handoff") is True
    clear_session("guard-handoff")


def test_sensitive_via_api(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("MOCK_AGENT", "true")
    import app.agents.credit_card as cc_mod
    import app.agents.teller as teller_mod
    import app.config as config_mod

    s = config_mod.Settings()
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    monkeypatch.setattr(cc_mod, "settings", s, raising=False)
    monkeypatch.setattr(teller_mod, "settings", s, raising=False)

    result = run_agent("我的验证码是666666", session_id="guard-sensitive")
    assert result["guard_passed"] is False
    clear_session("guard-sensitive")
