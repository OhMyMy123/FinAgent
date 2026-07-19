"""V5.2 Model Gateway tests."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import HumanMessage, SystemMessage

from app.main import app
from app.model_gateway import (
    clear_gateway_cache,
    gateway_stats,
    get_chat_model,
    get_gateway_config,
    invoke_with_failover,
    is_retryable_error,
    list_model_roles,
)


@pytest.fixture(autouse=True)
def _reset_gateway():
    clear_gateway_cache()
    gateway_stats().reset()
    yield
    clear_gateway_cache()
    gateway_stats().reset()


def test_is_retryable_error_markers():
    assert is_retryable_error(RuntimeError("HTTP 429 rate limit"))
    assert is_retryable_error(TimeoutError("timed out"))
    assert is_retryable_error(ConnectionError("connection error"))
    assert not is_retryable_error(ValueError("invalid json"))


def test_load_roles_from_yaml():
    cfg = get_gateway_config()
    assert "router" in cfg.roles
    assert "chat" in cfg.roles
    assert "fallback" in cfg.roles
    assert cfg.max_retries >= 1
    roles = {r["role"] for r in list_model_roles()}
    assert roles >= {"router", "chat", "fallback"}


def test_get_chat_model_pins_role_temperature():
    router = get_chat_model("router")
    chat = get_chat_model("chat")
    assert float(router.temperature) == 0.0
    assert float(chat.temperature) == 0.2


def test_failover_when_primary_fails(monkeypatch):
    from app.model_gateway import gateway as gw

    calls = {"n": 0}

    class Boom(Exception):
        pass

    class FakeLLM:
        def __init__(self, role: str):
            self.role = role

        def invoke(self, messages, config=None):
            calls["n"] += 1
            if self.role == "chat":
                raise Boom("503 service unavailable")
            msg = MagicMock()
            msg.content = "fallback-ok"
            return msg

    monkeypatch.setattr(gw, "get_chat_model", lambda role="chat": FakeLLM(role))
    monkeypatch.setattr(
        gw,
        "get_gateway_config",
        lambda: gw.GatewayConfig(
            version="test",
            max_retries=2,
            backoff_seconds=0.01,
            roles={
                "chat": gw.RoleConfig("chat", model="primary-model", temperature=0.2),
                "fallback": gw.RoleConfig("fallback", model="fallback-model", temperature=0.2),
                "router": gw.RoleConfig("router", model="router-model", temperature=0.0),
            },
        ),
    )
    # bypass resolve to keep model names from RoleConfig via Fake path
    monkeypatch.setattr(gw, "_resolve_model_name", lambda configured: configured or "x")

    result = invoke_with_failover(
        [SystemMessage(content="s"), HumanMessage(content="h")],
        role="chat",
    )
    assert result.content == "fallback-ok"
    assert result.role_used == "fallback"
    assert result.failovers >= 1
    assert gateway_stats().snapshot()["failover_count"] >= 1


def test_health_and_models_api():
    with TestClient(app) as client:
        h = client.get("/api/health")
        assert h.status_code == 200
        data = h.json()
        assert data["version"] == "5.7.0"
        assert data["model_gateway_enabled"] is True
        assert "chat" in data["model_roles"]
        assert "router" in data["model_roles"]

        r = client.get("/api/models")
        assert r.status_code == 200
        body = r.json()
        assert body["count"] >= 3
        assert any(i["role"] == "fallback" for i in body["items"])
