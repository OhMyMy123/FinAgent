"""Admin settings API ? read/write annotated .env."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture
def jwt_env(monkeypatch, tmp_path: Path):
    env_path = tmp_path / ".env"
    env_path.write_text(
        "MOCK_AGENT=true\nAUTH_MODE=jwt\nJWT_SECRET=test-admin-settings\nAUDIT_ENABLED=false\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("JWT_SECRET", "test-admin-settings")
    monkeypatch.setenv("AUTH_MODE", "jwt")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("MOCK_AGENT", "true")
    monkeypatch.setenv("AUDIT_ENABLED", "false")
    monkeypatch.delenv("FINAGENT_API_KEY", raising=False)

    import app.agents.credit_card as cc_mod
    import app.agents.teller as teller_mod
    import app.config as config_mod
    from tests.conftest import make_test_settings

    s = make_test_settings()
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    monkeypatch.setattr(config_mod, "env_file_path", lambda: env_path, raising=False)
    monkeypatch.setattr(cc_mod, "settings", s, raising=False)
    monkeypatch.setattr(teller_mod, "settings", s, raising=False)
    yield env_path


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _login(client: TestClient, username: str, password: str) -> str:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def test_admin_can_list_settings(jwt_env, client):
    token = _login(client, "admin", "admin123")
    r = client.get("/api/admin/settings", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["env_path"] == str(jwt_env)
    keys = {item["key"] for item in data["items"]}
    assert "MOCK_AGENT" in keys
    assert "RAG_BACKEND" in keys
    mock = next(i for i in data["items"] if i["key"] == "MOCK_AGENT")
    assert mock["kind"] == "bool"
    assert "true" in mock["choices"]


def test_non_admin_forbidden(jwt_env, client):
    token = _login(client, "customer", "customer123")
    r = client.get("/api/admin/settings", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 403


def test_admin_can_update_settings(jwt_env, client):
    token = _login(client, "admin", "admin123")
    r = client.put(
        "/api/admin/settings",
        headers={"Authorization": f"Bearer {token}"},
        json={"updates": {"MOCK_AGENT": "false", "RAG_BACKEND": "hybrid"}},
    )
    assert r.status_code == 200, r.text
    text = jwt_env.read_text(encoding="utf-8")
    assert "MOCK_AGENT=false" in text
    assert "RAG_BACKEND=hybrid" in text
    assert "Mock Agent" in text
    items = {i["key"]: i["value"] for i in r.json()["items"]}
    assert items["MOCK_AGENT"] == "false"
    assert items["RAG_BACKEND"] == "hybrid"


def test_invalid_choice_rejected(jwt_env, client):
    token = _login(client, "admin", "admin123")
    r = client.put(
        "/api/admin/settings",
        headers={"Authorization": f"Bearer {token}"},
        json={"updates": {"RAG_BACKEND": "not-a-backend"}},
    )
    assert r.status_code == 400
