"""V4.5 — HITL / Guard handoff tests"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.hitl.gate import intercept_tool_invoke, requires_confirmation
from app.hitl.store import clear_pending_store, get_pending
from app.main import app
from app.tools.registry import invoke_tool
from app.user_auth.tool_context import clear_current_tool_user, set_current_tool_user
from app.user_auth.models import CurrentUser


@pytest.fixture
def mock_env(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-jwt-hitl")
    monkeypatch.setenv("AUTH_MODE", "jwt")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("MOCK_AGENT", "true")
    monkeypatch.setenv("HITL_ENABLED", "true")
    monkeypatch.delenv("FINAGENT_API_KEY", raising=False)
    monkeypatch.delenv("JAVA_TOOL_BASE_URL", raising=False)

    import app.agents.credit_card as cc_mod
    import app.agents.teller as teller_mod
    import app.config as config_mod
    from app.hitl.rules import load_hitl_rules
    from tests.conftest import make_test_settings

    s = make_test_settings()
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    monkeypatch.setattr(cc_mod, "settings", s, raising=False)
    monkeypatch.setattr(teller_mod, "settings", s, raising=False)
    load_hitl_rules(force=True)
    clear_pending_store()
    yield s
    clear_pending_store()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _login(client: TestClient, username: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def test_requires_confirmation_for_ticket():
    assert requires_confirmation("create_service_ticket", {"title": "test"})
    assert not requires_confirmation("get_bill_summary", {"month": "2026-05"})


def test_requires_confirmation_installment_threshold():
    assert requires_confirmation("calculate_installment", {"amount": 3999, "periods": 6})
    assert not requires_confirmation("calculate_installment", {"amount": 500, "periods": 3})


def test_invoke_tool_returns_pending(mock_env):
    from app.hitl.context import set_hitl_context

    set_hitl_context(session_id="sess-hitl-1", scene="credit_card")
    set_current_tool_user(
        CurrentUser(user_id="c1", username="customer", role="customer", auth_method="jwt")
    )
    try:
        data = invoke_tool(
            "create_service_ticket",
            {"ticket_type": "test", "title": "demo ticket"},
        )
        assert data["code"] == "hitl_pending"
        assert get_pending(data["confirmation_id"]) is not None
    finally:
        clear_current_tool_user()


def test_due_date_workflow_awaits_confirmation(mock_env, client):
    token = _login(client, "customer", "customer123")
    r = client.post(
        "/api/chat",
        headers=_auth(token),
        json={"message": "\u8fd8\u6b3e\u65e5\u80fd\u6539\u523015\u53f7\u5417\uff1f", "scene": "auto"},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data.get("awaiting_confirmation") is True
    assert data.get("pending_action")
    assert data["pending_action"]["tool_name"] == "create_service_ticket"


def test_confirm_executes_ticket(mock_env, client):
    token = _login(client, "customer", "customer123")
    chat = client.post(
        "/api/chat",
        headers=_auth(token),
        json={"message": "\u8fd8\u6b3e\u65e5\u80fd\u6539\u523015\u53f7\u5417\uff1f", "scene": "auto"},
    )
    pending = chat.json()["pending_action"]
    sid = chat.json()["session_id"]
    confirm = client.post(
        "/api/chat/confirm",
        headers=_auth(token),
        json={
            "session_id": sid,
            "confirmation_id": pending["confirmation_id"],
            "approved": True,
        },
    )
    assert confirm.status_code == 200, confirm.text
    body = confirm.json()
    assert "WO-" in body["reply"] or body["tool_calls"]


def test_handoff_creates_ticket(mock_env, client):
    token = _login(client, "customer", "customer123")
    r = client.post(
        "/api/chat",
        headers=_auth(token),
        json={"message": "\u6211\u8981\u8f6c\u4eba\u5de5\u6295\u8bc9", "scene": "auto"},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data.get("handoff") is True
    assert data.get("handoff_ticket_id")
