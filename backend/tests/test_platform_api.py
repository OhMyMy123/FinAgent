"""V2.5 — 平台化 API 测试（会话、批量、鉴权、结构化响应）"""

import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.session_store import clear_session, get_session_detail


def _parse_sse(body: str) -> list[dict]:
    events = []
    for line in body.splitlines():
        if not line.startswith("data: "):
            continue
        payload = line[6:].strip()
        if payload == "[DONE]":
            continue
        events.append(json.loads(payload))
    return events


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.mark.integration
def test_health_v33(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["version"] == "5.7.0"
    assert "api_key_required" in data
    assert data["java_tool_backend"] == "local"


@pytest.mark.integration
def test_chat_structured_response(mock_mode, client):
    sid = "platform-structured"
    r = client.post(
        "/api/chat",
        json={"message": "查2026-05账单", "session_id": sid, "scene": "auto"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["request_id"]
    assert "get_bill_summary" in data["tools_used"]
    assert data["guard_violations"] == []
    assert data["scene"] == "credit_card"
    clear_session(sid)


@pytest.mark.integration
def test_chat_guard_violations_structured(mock_mode, client):
    sid = "platform-guard"
    r = client.post(
        "/api/chat",
        json={"message": "我的验证码是666666", "session_id": sid, "scene": "auto"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["guard_passed"] is False
    assert len(data["guard_violations"]) >= 1
    clear_session(sid)


@pytest.mark.integration
def test_session_lifecycle(mock_mode, client):
    sid = "platform-session-life"
    r = client.post(
        "/api/chat",
        json={"message": "查2026-05账单", "session_id": sid, "scene": "auto"},
    )
    assert r.status_code == 200

    listed = client.get("/api/sessions")
    assert listed.status_code == 200
    ids = {s["session_id"] for s in listed.json()}
    assert sid in ids

    detail = client.get(f"/api/sessions/{sid}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["session_id"] == sid
    assert body["last_scene"] == "credit_card"
    assert body["message_count"] >= 2

    deleted = client.delete(f"/api/sessions/{sid}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True

    missing = client.get(f"/api/sessions/{sid}")
    assert missing.status_code == 404
    assert missing.json()["code"] == "session_not_found"


@pytest.mark.integration
def test_session_not_found(client):
    r = client.get("/api/sessions/does-not-exist-xyz")
    assert r.status_code == 404
    assert r.json()["code"] == "session_not_found"


@pytest.mark.integration
def test_chat_batch(mock_mode, client):
    r = client.post(
        "/api/chat/batch",
        json={
            "items": [
                {"message": "查2026-05账单", "session_id": "batch-a", "scene": "auto"},
                {"message": "大额取款需要预约吗？", "session_id": "batch-b", "scene": "teller"},
            ]
        },
    )
    assert r.status_code == 200
    data = r.json()
    assert data["request_id"]
    assert len(data["results"]) == 2
    assert data["results"][0]["scene"] == "credit_card"
    assert data["results"][1]["scene"] == "teller"
    assert all(item["request_id"] for item in data["results"])
    clear_session("batch-a")
    clear_session("batch-b")


@pytest.mark.integration
def test_stream_includes_request_id(mock_mode, client):
    sid = "platform-stream-req"
    r = client.post(
        "/api/chat/stream",
        json={"message": "查2026-05账单", "session_id": sid, "scene": "auto"},
    )
    assert r.status_code == 200
    assert r.headers.get("x-request-id")
    events = _parse_sse(r.text)
    assert any(e.get("type") == "request" for e in events)
    done = next(e for e in events if e.get("type") == "done")
    assert done.get("request_id")
    assert done.get("tools_used")
    clear_session(sid)


@pytest.mark.integration
def test_api_key_required(mock_mode, monkeypatch, client):
    monkeypatch.setenv("FINAGENT_API_KEY", "test-secret-key")
    import app.config as config_mod

    monkeypatch.setattr(config_mod, "settings", config_mod.Settings(), raising=False)

    blocked = client.post("/api/chat", json={"message": "hello"})
    assert blocked.status_code == 401
    assert blocked.json()["code"] == "unauthorized"

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["api_key_required"] is True

    ok = client.post(
        "/api/chat",
        json={"message": "查2026-05账单", "session_id": "auth-ok"},
        headers={"Authorization": "Bearer test-secret-key"},
    )
    assert ok.status_code == 200
    clear_session("auth-ok")

    bad = client.post(
        "/api/chat",
        json={"message": "hello"},
        headers={"Authorization": "Bearer wrong-key"},
    )
    assert bad.status_code == 401
    assert bad.json()["code"] == "invalid_api_key"


@pytest.mark.integration
def test_touch_session_without_messages():
    from app.session_store import clear_session, get_session_detail, touch_session

    sid = "meta-only-session"
    touch_session(sid, scene="credit_card", message_count=0)
    detail = get_session_detail(sid)
    assert detail is not None
    assert detail["last_scene"] == "credit_card"
    clear_session(sid)
