"""V4.2/V4.3 user JWT auth tests"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.session_store import clear_session, touch_session
from app.user_auth.jwt_tokens import create_access_token
from app.user_auth.models import CurrentUser
from app.user_auth.users import authenticate_user
from tests.conftest import make_test_settings

WEALTH_AUTO_MSG = "\u6211\u670910\u4e07\u95f2\u94b1\u600e\u4e48\u7a33\u5065\u7406\u8d22\uff1f"
TELLER_MSG = "\u5927\u989d\u53d6\u6b3e\u9700\u8981\u9884\u7ea6\u5417\uff1f"
BILL_MSG = "\u67e52026-05\u8d26\u5355"


@pytest.fixture
def jwt_env(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-jwt-secret-v42")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("MOCK_AGENT", "true")
    monkeypatch.delenv("FINAGENT_API_KEY", raising=False)
    monkeypatch.delenv("JAVA_TOOL_BASE_URL", raising=False)
    import app.agents.credit_card as cc_mod
    import app.agents.teller as teller_mod
    import app.config as config_mod
    from tests.conftest import make_test_settings

    s = make_test_settings()
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    monkeypatch.setattr(cc_mod, "settings", s, raising=False)
    monkeypatch.setattr(teller_mod, "settings", s, raising=False)
    return s


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def test_authenticate_demo_users():
    user = authenticate_user("teller", "teller123")
    assert user is not None
    assert user.role == "teller"
    assert authenticate_user("teller", "wrong") is None


def test_login_returns_jwt(jwt_env, client):
    r = client.post("/api/auth/login", json={"username": "customer", "password": "customer123"})
    assert r.status_code == 200
    data = r.json()
    assert data["access_token"]
    assert data["token_type"] == "bearer"
    assert data["user"]["role"] == "customer"


def test_login_invalid_credentials(jwt_env, client):
    r = client.post("/api/auth/login", json={"username": "customer", "password": "bad"})
    assert r.status_code == 401
    assert r.json()["code"] == "invalid_credentials"


def test_jwt_required_when_enabled(jwt_env, client):
    blocked = client.post("/api/chat", json={"message": BILL_MSG, "session_id": "jwt-block"})
    assert blocked.status_code == 401
    assert blocked.json()["code"] == "unauthorized"


def _auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_customer_cannot_access_teller_scene(jwt_env, client):
    login = client.post("/api/auth/login", json={"username": "customer", "password": "customer123"})
    token = login.json()["access_token"]
    r = client.post(
        "/api/chat",
        json={"message": TELLER_MSG, "session_id": "cust-teller", "scene": "teller"},
        headers=_auth_header(token),
    )
    assert r.status_code == 403
    assert r.json()["code"] == "scene_forbidden"


def test_customer_auto_routes_wealth_blocked(jwt_env, client):
    login = client.post("/api/auth/login", json={"username": "customer", "password": "customer123"})
    token = login.json()["access_token"]
    r = client.post(
        "/api/chat",
        json={
            "message": WEALTH_AUTO_MSG,
            "session_id": "cust-wealth-auto",
            "scene": "auto",
        },
        headers=_auth_header(token),
    )
    assert r.status_code == 403
    assert r.json()["code"] == "scene_forbidden"
    assert "wealth" in r.json()["message"]


def test_customer_auto_credit_card_still_allowed(jwt_env, client):
    login = client.post("/api/auth/login", json={"username": "customer", "password": "customer123"})
    token = login.json()["access_token"]
    r = client.post(
        "/api/chat",
        json={"message": BILL_MSG, "session_id": "cust-cc-auto", "scene": "auto"},
        headers=_auth_header(token),
    )
    assert r.status_code == 200
    assert "8520" in r.json()["reply"].replace(",", "")
    clear_session("cust-cc-auto")


def test_teller_can_access_teller_scene(jwt_env, client):
    login = client.post("/api/auth/login", json={"username": "teller", "password": "teller123"})
    token = login.json()["access_token"]
    r = client.post(
        "/api/chat",
        json={"message": TELLER_MSG, "session_id": "teller-ok", "scene": "teller"},
        headers=_auth_header(token),
    )
    assert r.status_code == 200
    clear_session("teller-ok")


def test_session_isolation_between_users(jwt_env, client):
    teller_login = client.post("/api/auth/login", json={"username": "teller", "password": "teller123"})
    teller_token = teller_login.json()["access_token"]
    sid = "iso-session-1"
    ok = client.post(
        "/api/chat",
        json={"message": TELLER_MSG, "session_id": sid, "scene": "teller"},
        headers=_auth_header(teller_token),
    )
    assert ok.status_code == 200

    customer_login = client.post("/api/auth/login", json={"username": "customer", "password": "customer123"})
    customer_token = customer_login.json()["access_token"]
    blocked = client.get(f"/api/sessions/{sid}", headers=_auth_header(customer_token))
    assert blocked.status_code == 403
    assert blocked.json()["code"] == "session_forbidden"

    owner = client.get(f"/api/sessions/{sid}", headers=_auth_header(teller_token))
    assert owner.status_code == 200
    assert owner.json()["user_id"] == "teller_001"
    clear_session(sid)


def test_auth_me(jwt_env, client):
    user = CurrentUser(
        user_id="admin_001",
        username="admin",
        role="admin",
        display_name="Admin",
    )
    token = create_access_token(user)
    r = client.get("/api/auth/me", headers=_auth_header(token))
    assert r.status_code == 200
    assert r.json()["role"] == "admin"


def test_health_exposes_auth_mode(jwt_env, client):
    data = client.get("/api/health").json()
    assert data["version"] == "5.7.0"
    assert data["jwt_enabled"] is True
    assert data["auth_mode"] == "jwt"


def test_api_key_still_works_with_jwt_and_api_key(jwt_env, monkeypatch, client):
    monkeypatch.setenv("FINAGENT_API_KEY", "service-key-v42")
    import app.config as config_mod

    s = make_test_settings()
    s.finagent_api_key = "service-key-v42"
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    r = client.post(
        "/api/chat",
        json={"message": BILL_MSG, "session_id": "svc-key"},
        headers={"Authorization": "Bearer service-key-v42"},
    )
    assert r.status_code == 200
    clear_session("svc-key")


def test_list_sessions_filtered_by_user(jwt_env, client):
    touch_session("orphan", scene="credit_card", user_id="teller_001")
    teller_login = client.post("/api/auth/login", json={"username": "teller", "password": "teller123"})
    teller_token = teller_login.json()["access_token"]
    listed = client.get("/api/sessions", headers=_auth_header(teller_token))
    assert listed.status_code == 200
    ids = {item["session_id"] for item in listed.json()}
    assert "orphan" in ids
    clear_session("orphan")
