"""V3.2 — LangGraph Checkpoint 测试"""

import json

import pytest

from app.checkpoint import get_thread_checkpoint, reset_langgraph_checkpointer
from app.orchestrator import get_orchestrator_checkpoint, reset_orchestrator_graph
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


@pytest.fixture(autouse=True)
def reset_checkpoint_state():
    reset_langgraph_checkpointer()
    reset_orchestrator_graph()
    yield
    reset_langgraph_checkpointer()
    reset_orchestrator_graph()


@pytest.mark.integration
def test_health_v33_checkpoint(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["version"] == "3.6.0"
    assert data["checkpoint_backend"] == "memory"
    assert data["message_store_backend"] == "memory"


@pytest.mark.integration
def test_sync_chat_persists_checkpoint(mock_mode, client):
    sid = "ckpt-sync-001"
    clear_session(sid)
    r = client.post(
        "/api/chat",
        json={"message": "查2026-05账单", "session_id": sid, "scene": "auto"},
    )
    assert r.status_code == 200
    assert "8520.35" in r.json()["reply"]

    ckpt = client.get(f"/api/checkpoints/{sid}")
    assert ckpt.status_code == 200
    data = ckpt.json()
    assert data["thread_id"] == sid
    assert data["scene"] == "credit_card"
    assert data["checkpoint_id"]
    assert "8520.35" in (data["last_reply"] or "")
    assert data["values"]["resolved_scene"] == "credit_card"
    clear_session(sid)


@pytest.mark.integration
def test_stream_chat_persists_checkpoint(mock_mode, client):
    sid = "ckpt-stream-001"
    clear_session(sid)
    with client.stream(
        "POST",
        "/api/chat/stream",
        json={"message": "查2026-05账单", "session_id": sid, "scene": "auto"},
    ) as response:
        body = "".join(response.iter_text())

    done = [e for e in _parse_sse(body) if e.get("type") == "done"]
    assert done
    assert "8520.35" in done[0]["reply"]

    detail = get_orchestrator_checkpoint(sid)
    assert detail is not None
    assert detail["scene"] == "credit_card"
    assert "8520.35" in (detail["last_reply"] or "")
    clear_session(sid)


@pytest.mark.integration
def test_checkpoint_not_found(client):
    r = client.get("/api/checkpoints/no-such-thread")
    assert r.status_code == 404
    assert r.json()["code"] == "checkpoint_not_found"


@pytest.mark.integration
def test_delete_session_clears_checkpoint(mock_mode, client):
    sid = "ckpt-delete-001"
    clear_session(sid)
    client.post(
        "/api/chat",
        json={"message": "查2026-05账单", "session_id": sid, "scene": "auto"},
    )
    assert get_thread_checkpoint(sid) is not None

    delete_r = client.delete(f"/api/sessions/{sid}")
    assert delete_r.status_code == 200
    assert get_thread_checkpoint(sid) is None

    ckpt_r = client.get(f"/api/checkpoints/{sid}")
    assert ckpt_r.status_code == 404


@pytest.mark.integration
def test_multiturn_same_thread_updates_checkpoint(mock_mode, client):
    sid = "ckpt-multiturn-001"
    clear_session(sid)

    client.post(
        "/api/chat",
        json={"message": "查2026-05账单", "session_id": sid, "scene": "auto"},
    )
    client.post(
        "/api/chat",
        json={"message": "大额取款需要预约吗？", "session_id": sid, "scene": "auto"},
    )

    detail = get_orchestrator_checkpoint(sid)
    assert detail is not None
    assert detail["scene"] == "teller"
    assert "预约" in (detail["last_reply"] or "")
    clear_session(sid)
