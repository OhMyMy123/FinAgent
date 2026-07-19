"""V4.3 — Tool ACL 测试"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.tools.bill import get_bill_summary
from app.user_auth.models import CurrentUser
from app.user_auth.tool_access import list_allowed_tools, tool_allowed, tool_access_denied_response
from app.user_auth.tool_context import clear_current_tool_user, set_current_tool_user
from app.user_auth.users import authenticate_user
from tests.conftest import make_test_settings


@pytest.fixture
def jwt_env(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-jwt-secret-v43")
    monkeypatch.setenv("AUTH_MODE", "jwt")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("MOCK_AGENT", "true")
    monkeypatch.delenv("FINAGENT_API_KEY", raising=False)
    import app.agents.credit_card as cc_mod
    import app.agents.teller as teller_mod
    import app.config as config_mod

    s = make_test_settings()
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    monkeypatch.setattr(cc_mod, "settings", s, raising=False)
    monkeypatch.setattr(teller_mod, "settings", s, raising=False)
    return s


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _user(role: str) -> CurrentUser:
    mapping = {
        "customer": ("customer_001", "customer"),
        "teller": ("teller_001", "teller"),
        "admin": ("admin_001", "admin"),
    }
    uid, username = mapping[role]
    return CurrentUser(user_id=uid, username=username, role=role, display_name=role, auth_method="jwt")


def test_customer_allowed_credit_tools():
    user = _user("customer")
    assert tool_allowed(user, "get_bill_summary")
    assert tool_allowed(user, "create_service_ticket")
    assert not tool_allowed(user, "search_teller_knowledge")


def test_teller_allowed_kb_only():
    user = _user("teller")
    assert tool_allowed(user, "search_teller_knowledge")
    assert not tool_allowed(user, "get_bill_summary")


def test_admin_has_all_tools():
    user = _user("admin")
    tools = list_allowed_tools(user)
    assert "get_bill_summary" in tools
    assert "search_teller_knowledge" in tools
    assert "search_wealth_products" in tools


def test_tool_access_denied_response_with_context(jwt_env):
    set_current_tool_user(_user("teller"))
    try:
        denied = tool_access_denied_response("get_bill_summary")
        assert denied is not None
        assert denied["code"] == "tool_forbidden"
        result = get_bill_summary("2026-05")
        assert result["code"] == "tool_forbidden"
    finally:
        clear_current_tool_user()


def test_customer_chat_bill_ok(jwt_env, client):
    login = client.post("/api/auth/login", json={"username": "customer", "password": "customer123"})
    token = login.json()["access_token"]
    r = client.post(
        "/api/chat",
        json={"message": "查2026-05账单", "session_id": "tool-acl-cc", "scene": "auto"},
        headers=_auth_header(token),
    )
    assert r.status_code == 200
    assert "8520" in r.json()["reply"].replace(",", "")
    tools = [t["name"] for t in r.json()["tool_calls"]]
    assert "get_bill_summary" in tools


def test_auth_tools_api(jwt_env, client):
    login = client.post("/api/auth/login", json={"username": "teller", "password": "teller123"})
    token = login.json()["access_token"]
    r = client.get("/api/auth/tools", headers=_auth_header(token))
    assert r.status_code == 200
    data = r.json()
    assert data["role"] == "teller"
    assert data["tool_acl_enabled"] is True
    assert "search_teller_knowledge" in data["allowed_tools"]
    assert "get_bill_summary" not in data["allowed_tools"]


def test_health_exposes_tool_acl(jwt_env, client):
    data = client.get("/api/health").json()
    assert data["version"] == "5.7.0"
    assert data["tool_acl_enabled"] is True
