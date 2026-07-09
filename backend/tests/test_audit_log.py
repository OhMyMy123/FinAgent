"""V4.4 — Audit log tests"""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.audit.recorder import list_audit_events, reset_audit_store
from app.main import app
from app.tools.bill import get_bill_summary
from app.user_auth.models import CurrentUser
from app.user_auth.tool_context import clear_current_tool_user, set_current_tool_user
from app.user_auth.users import authenticate_user


@pytest.fixture
def jwt_env(monkeypatch):
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    audit_path = Path(tmp.name)

    monkeypatch.setenv("JWT_SECRET", "test-jwt-secret-v44")
    monkeypatch.setenv("AUTH_MODE", "jwt")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("MOCK_AGENT", "true")
    monkeypatch.setenv("AUDIT_ENABLED", "true")
    monkeypatch.setenv("AUDIT_DB_PATH", str(audit_path))
    monkeypatch.delenv("FINAGENT_API_KEY", raising=False)
    monkeypatch.delenv("JAVA_TOOL_BASE_URL", raising=False)

    import app.agents.credit_card as cc_mod
    import app.agents.teller as teller_mod
    import app.config as config_mod
    from app.audit.recorder import init_audit_from_settings
    from tests.conftest import make_test_settings

    s = make_test_settings()
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    monkeypatch.setattr(cc_mod, "settings", s, raising=False)
    monkeypatch.setattr(teller_mod, "settings", s, raising=False)
    reset_audit_store(audit_path)
    init_audit_from_settings()
    yield s
    try:
        audit_path.unlink(missing_ok=True)
    except OSError:
        pass


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _login(client: TestClient, username: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def _user(role: str) -> CurrentUser:
    mapping = {
        "customer": ("customer_001", "customer"),
        "admin": ("admin_001", "admin"),
    }
    uid, username = mapping[role]
    return CurrentUser(user_id=uid, username=username, role=role, display_name=role, auth_method="jwt")


def test_login_records_auth_event(jwt_env, client):
    _login(client, "admin", "admin123")
    events = list_audit_events(event_type="auth.login")
    assert len(events) >= 1
    assert events[0]["outcome"] == "success"
    assert events[0]["username"] == "admin"


def test_login_failure_records_denied(jwt_env, client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
    assert r.status_code == 401
    events = [e for e in list_audit_events(event_type="auth.login") if e["outcome"] == "denied"]
    assert any(e.get("detail", {}).get("username") == "admin" for e in events)


def test_chat_records_request_and_response(jwt_env, client):
    token = _login(client, "customer", "customer123")
    r = client.post(
        "/api/chat",
        headers=_auth_header(token),
        json={"message": "\u67e52026-05\u8d26\u5355", "scene": "credit_card"},
    )
    assert r.status_code == 200, r.text
    req_events = list_audit_events(event_type="chat.request")
    resp_events = list_audit_events(event_type="chat.response")
    assert len(req_events) >= 1
    assert len(resp_events) >= 1
    assert req_events[0]["role"] == "customer"
    assert resp_events[0]["outcome"] in ("success", "corrected")


def test_scene_denied_records_acl_event(jwt_env, client):
    token = _login(client, "customer", "customer123")
    r = client.post(
        "/api/chat",
        headers=_auth_header(token),
        json={"message": "\u7406\u8d22\u4ea7\u54c1\u63a8\u8350", "scene": "wealth"},
    )
    assert r.status_code == 403
    events = list_audit_events(event_type="acl.scene_denied")
    assert len(events) >= 1
    assert events[0]["outcome"] == "denied"


def test_tool_invoke_recorded(jwt_env):
    set_current_tool_user(_user("customer"))
    try:
        result = get_bill_summary("2026-05")
        assert "error" not in result or result.get("month")
    finally:
        clear_current_tool_user()
    events = list_audit_events(event_type="tool.invoke")
    assert any(e.get("tool_name") == "get_bill_summary" for e in events)


def test_admin_can_query_audit_api(jwt_env, client):
    token = _login(client, "admin", "admin123")
    client.post(
        "/api/chat",
        headers=_auth_header(token),
        json={"message": "\u67e52026-05\u8d26\u5355", "scene": "credit_card"},
    )
    r = client.get("/api/audit/events?limit=10", headers=_auth_header(token))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["audit_enabled"] is True
    assert data["count"] >= 1
    assert len(data["events"]) >= 1


def test_customer_cannot_query_audit_api(jwt_env, client):
    token = _login(client, "customer", "customer123")
    r = client.get("/api/audit/events", headers=_auth_header(token))
    assert r.status_code == 403
    assert r.json()["code"] == "audit_forbidden"
