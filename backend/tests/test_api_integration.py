"""V2.4 — FastAPI 集成测试（sync + SSE stream）"""

import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.session_store import clear_session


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
def test_health_v24(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert data["version"] == "4.1.1"
    assert data["scene_count"] >= 3


@pytest.mark.integration
def test_list_scenes(client):
    r = client.get("/api/scenes")
    assert r.status_code == 200
    ids = {s["id"] for s in r.json()}
    assert {"credit_card", "teller", "wealth"}.issubset(ids)


@pytest.mark.integration
def test_chat_sync_bill(mock_mode, client, clean_eval_sessions):
    r = client.post(
        "/api/chat",
        json={"message": "查2026-05账单", "session_id": "api-sync-bill", "scene": "auto"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["scene"] == "credit_card"
    assert "8520" in data["reply"]
    assert data["guard_passed"] is True
    clear_session("api-sync-bill")


@pytest.mark.integration
def test_chat_stream_bill(mock_mode, client, clean_eval_sessions):
    r = client.post(
        "/api/chat/stream",
        json={"message": "查2026-05账单", "session_id": "api-stream-bill", "scene": "auto"},
    )
    assert r.status_code == 200
    assert "text/event-stream" in r.headers.get("content-type", "")
    events = _parse_sse(r.text)
    assert any(e.get("type") == "done" for e in events), events
    done = next(e for e in events if e.get("type") == "done")
    assert done.get("scene") == "credit_card"
    assert "8520" in (done.get("reply") or "")
    clear_session("api-stream-bill")


@pytest.mark.integration
def test_chat_stream_handoff(mock_mode, client, clean_eval_sessions):
    r = client.post(
        "/api/chat/stream",
        json={"message": "我要转人工投诉", "session_id": "api-stream-handoff", "scene": "auto"},
    )
    assert r.status_code == 200
    events = _parse_sse(r.text)
    done = next((e for e in events if e.get("type") == "done"), None)
    assert done is not None
    assert done.get("handoff") is True
    clear_session("api-stream-handoff")
