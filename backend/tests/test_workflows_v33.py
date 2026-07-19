"""V3.3 — 多 Agent 协作链路测试"""

import json

import pytest

from app.session_store import clear_session
from app.workflows.registry import load_workflows, resolve_workflow_by_keywords
from app.workflows.runner import reset_workflow_graph


@pytest.fixture(autouse=True)
def reset_workflow_state():
    load_workflows(force=True)
    reset_workflow_graph()
    yield
    reset_workflow_graph()


@pytest.mark.integration
def test_health_v33(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["version"] == "5.7.0"
    assert data["workflow_count"] == 3


@pytest.mark.integration
def test_list_workflows(client):
    r = client.get("/api/workflows")
    assert r.status_code == 200
    ids = {w["id"] for w in r.json()}
    assert ids == {"anomaly_detection", "installment_plan", "due_date_change"}


@pytest.mark.integration
def test_resolve_workflow_triggers():
    assert resolve_workflow_by_keywords("这月账单有没有异常消费？", "credit_card") == "anomaly_detection"
    assert resolve_workflow_by_keywords("京东那笔想分6期", "credit_card") == "installment_plan"
    assert resolve_workflow_by_keywords("还款日能改到15号吗？", "credit_card") == "due_date_change"
    assert resolve_workflow_by_keywords("查2026-05账单", "credit_card") is None


@pytest.mark.integration
def test_anomaly_detection_workflow(mock_mode, client):
    sid = "wf-anomaly"
    clear_session(sid)
    r = client.post(
        "/api/chat",
        json={"message": "这月账单有没有异常消费？", "session_id": sid, "scene": "auto"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["workflow_id"] == "anomaly_detection"
    assert data["agents_used"] == ["bill_fetcher", "anomaly_analyzer", "report_writer"]
    assert "异常消费分析报告" in data["reply"]
    assert "get_bill_summary" in data["tools_used"]
    clear_session(sid)


@pytest.mark.integration
def test_installment_plan_workflow(mock_mode, client):
    sid = "wf-installment"
    clear_session(sid)
    r = client.post(
        "/api/chat",
        json={"message": "京东那笔3999的消费想分6期", "session_id": sid, "scene": "credit_card"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["workflow_id"] == "installment_plan"
    assert "installment_calculator" in data["agents_used"]
    assert "分期方案" in data["reply"]
    assert "calculate_installment" in data["tools_used"]
    clear_session(sid)


@pytest.mark.integration
def test_due_date_change_workflow(mock_mode, client):
    sid = "wf-due-date"
    clear_session(sid)
    r = client.post(
        "/api/chat",
        json={"message": "还款日能改到15号吗？", "session_id": sid, "scene": "auto"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["workflow_id"] == "due_date_change"
    assert data["agents_used"][-1] == "ticket_creator"
    assert "WO-" in data["reply"] or "工单" in data["reply"]
    assert "create_service_ticket" in data["tools_used"]
    clear_session(sid)


@pytest.mark.integration
def test_workflow_stream(mock_mode, client):
    sid = "wf-stream"
    clear_session(sid)
    with client.stream(
        "POST",
        "/api/chat/stream",
        json={"message": "这月有没有可疑消费？", "session_id": sid, "scene": "auto"},
    ) as response:
        body = "".join(response.iter_text())

    events = []
    for line in body.splitlines():
        if line.startswith("data: ") and line[6:].strip() != "[DONE]":
            events.append(json.loads(line[6:]))

    done = [e for e in events if e.get("type") == "done"]
    assert done
    assert done[0]["workflow_id"] == "anomaly_detection"
    assert len(done[0].get("agents_used") or []) == 3
    clear_session(sid)


@pytest.mark.integration
def test_simple_bill_still_single_agent(mock_mode, client):
    sid = "wf-single"
    clear_session(sid)
    r = client.post(
        "/api/chat",
        json={"message": "查2026-05账单", "session_id": sid, "scene": "auto"},
    )
    data = r.json()
    assert data.get("workflow_id") in (None, "")
    assert not data.get("agents_used")
    clear_session(sid)
