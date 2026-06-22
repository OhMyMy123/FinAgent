"""V2.2 — YAML 场景插件测试"""

import pytest

from app.agent import run_agent
from app.scene_registry import get_scene, list_scenes, reload_scenes, resolve_scene
from app.session_store import clear_session


def test_load_all_scene_yaml():
    reload_scenes()
    scenes = list_scenes()
    ids = {s.id for s in scenes}
    assert ids == {"credit_card", "teller", "wealth"}


def test_resolve_scene_explicit():
    reload_scenes()
    assert resolve_scene("任意问题", "wealth") == "wealth"
    assert resolve_scene("任意问题", "unknown") == "credit_card"


def test_auto_route_wealth():
    reload_scenes()
    assert resolve_scene("我有10万闲钱怎么理财", "auto") == "wealth"
    assert resolve_scene("帮我对比余额宝和基金", "auto") == "wealth"


def test_auto_route_teller_over_wealth_on_dual_record():
    """「双录」属柜员合规，优先级高于理财关键词。"""
    reload_scenes()
    msg = "理财产品销售为什么要双录"
    assert resolve_scene(msg, "auto") == "teller"


def test_auto_route_teller_cash_withdrawal_paraphrase():
    reload_scenes()
    assert resolve_scene("取现超过五万需要预约吗", "auto") == "teller"


def test_wealth_plugin_mock(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("MOCK_AGENT", "true")
    import app.agents.credit_card as cc_mod
    import app.agents.teller as teller_mod
    import app.config as config_mod

    s = config_mod.Settings()
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    monkeypatch.setattr(cc_mod, "settings", s, raising=False)
    monkeypatch.setattr(teller_mod, "settings", s, raising=False)

    reload_scenes()
    result = run_agent("我有10万闲钱怎么稳健理财", session_id="yaml-wealth", scene="wealth")
    assert result["scene"] == "wealth"
    assert "search_wealth_products" in [t.name for t in result["tool_calls"]]
    assert "稳健享利" in result["reply"] or "3.20" in result["reply"]
    clear_session("yaml-wealth")


def test_wealth_scene_definition():
    reload_scenes()
    wealth = get_scene("wealth")
    assert wealth is not None
    assert wealth.is_plugin
    assert wealth.handler == "plugin"
    assert len(wealth.tools) == 1
    assert wealth.tools[0].name == "search_wealth_products"


def test_stream_astream_turn_argument_order(monkeypatch):
    """回归：astream_turn 参数顺序为 (message, scene_id, session_id)。"""
    import asyncio

    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("MOCK_AGENT", "true")
    import app.agents.credit_card as cc_mod
    import app.agents.teller as teller_mod
    import app.config as config_mod

    s = config_mod.Settings()
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    monkeypatch.setattr(cc_mod, "settings", s, raising=False)
    monkeypatch.setattr(teller_mod, "settings", s, raising=False)

    from app.orchestrator import aiter_agent_stream

    async def _collect():
        events = []
        async for ev in aiter_agent_stream("查2026-05账单", session_id="stream-order", scene="auto"):
            events.append(ev)
        return events

    events = asyncio.run(_collect())
    assert any(e.get("type") == "done" for e in events), events
    done = next(e for e in events if e.get("type") == "done")
    assert done.get("scene") == "credit_card"
    assert "8520" in (done.get("reply") or "") or any(
        "8520" in (e.get("content") or "") for e in events if e.get("type") == "token"
    )
    clear_session("stream-order")
