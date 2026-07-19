"""V3.1 — Java Tool HTTP 客户端与 bill 路由测试"""

from unittest.mock import patch

import pytest

from app.tools.bill import get_bill_summary, list_transactions


@pytest.fixture
def enable_java_tools(monkeypatch):
    monkeypatch.setenv("JAVA_TOOL_BASE_URL", "http://127.0.0.1:8080")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("MOCK_AGENT", "true")
    import app.config as config_mod

    monkeypatch.setattr(config_mod, "settings", config_mod.Settings(), raising=False)


def test_local_bill_summary_default():
    result = get_bill_summary("2026-05")
    assert result["total_amount"] == 8520.35
    assert result["card_last4"] == "6688"


def test_local_list_transactions_foreign():
    result = list_transactions("2026-05", merchant_keyword="境外")
    assert result["count"] >= 1
    assert "Amazon" in result["transactions"][0]["merchant"]


def test_bill_summary_routes_to_java_client(enable_java_tools, monkeypatch):
    called = {}

    def fake_fetch(month: str):
        called["month"] = month
        return {
            "user_name": "张先生",
            "card_last4": "6688",
            "month": month,
            "total_amount": 8520.35,
            "min_payment": 852.04,
            "due_date": "2026-06-15",
            "credit_limit": 50000,
            "used_limit": 23450.0,
            "source": "java",
        }

    monkeypatch.setattr("app.tools.bill_client.fetch_bill_summary", fake_fetch)
    result = get_bill_summary("2026-05")
    assert called["month"] == "2026-05"
    assert result["source"] == "java"
    assert result["total_amount"] == 8520.35


def test_list_transactions_routes_to_java_client(enable_java_tools, monkeypatch):
    def fake_fetch(month, min_amount=0, limit=20, merchant_keyword=""):
        return {
            "month": month,
            "min_amount": min_amount,
            "merchant_keyword": merchant_keyword,
            "count": 1,
            "transactions": [{"date": "2026-05-02", "merchant": "京东", "amount": 3999.0, "category": "购物"}],
        }

    monkeypatch.setattr("app.tools.bill_client.fetch_list_transactions", fake_fetch)
    result = list_transactions("2026-05", min_amount=1000, merchant_keyword="")
    assert result["count"] == 1
    assert result["transactions"][0]["amount"] == 3999.0


def test_bill_client_builds_urls(enable_java_tools):
    from app.tools.bill_client import fetch_bill_summary, fetch_list_transactions

    with patch("app.tools.bill_client._get_json") as mock_get:
        mock_get.return_value = {"total_amount": 1}
        fetch_bill_summary("2026-05")
        assert mock_get.call_args[0][0] == "/api/bills/2026-05/summary"

        mock_get.return_value = {"count": 0}
        fetch_list_transactions("2026-05", min_amount=1000, limit=5, merchant_keyword="京东")
        assert mock_get.call_args[0][0] == "/api/bills/2026-05/transactions"
        assert mock_get.call_args[0][1]["minAmount"] == 1000
        assert mock_get.call_args[0][1]["limit"] == 5
        assert mock_get.call_args[0][1]["merchantKeyword"] == "京东"


@pytest.mark.integration
def test_health_reports_java_tool_backend(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["version"] == "5.7.0"
    assert data["java_tool_backend"] == "local"
    assert data.get("java_tool_base_url") in (None, "")


@pytest.mark.integration
def test_chat_uses_java_tools_when_configured(mock_mode, monkeypatch, client):
    monkeypatch.setenv("JAVA_TOOL_BASE_URL", "http://127.0.0.1:8080")
    import app.config as config_mod

    monkeypatch.setattr(config_mod, "settings", config_mod.Settings(), raising=False)

    def fake_summary(month: str):
        return {
            "user_name": "张先生",
            "card_last4": "6688",
            "month": month,
            "total_amount": 8520.35,
            "min_payment": 852.04,
            "due_date": "2026-06-15",
            "credit_limit": 50000,
            "used_limit": 23450.0,
        }

    monkeypatch.setattr("app.tools.bill_client.fetch_bill_summary", fake_summary)

    r = client.post(
        "/api/chat",
        json={"message": "查2026-05账单", "session_id": "java-tool-chat", "scene": "auto"},
    )
    assert r.status_code == 200
    assert "8520" in r.json()["reply"]
    from app.session_store import clear_session

    clear_session("java-tool-chat")


def test_installment_routes_to_java_client(enable_java_tools, monkeypatch):
    def fake_calc(amount, periods, annual_fee_rate=0.072):
        return {"monthly_payment": 680.0, "periods": periods, "principal": amount, "source": "java"}

    monkeypatch.setattr("app.tools.bill_client.fetch_calculate_installment", fake_calc)
    from app.tools.installment import calculate_installment

    result = calculate_installment(3999, 6)
    assert result["source"] == "java"
    assert result["monthly_payment"] == 680.0


def test_card_rules_routes_to_java_client(enable_java_tools, monkeypatch):
    def fake_rules(rule_type):
        return {"rule_type": rule_type, "title": "Java Rules", "source": "java"}

    monkeypatch.setattr("app.tools.bill_client.fetch_card_rules", fake_rules)
    from app.tools.card_rules import query_card_rules

    result = query_card_rules("due_date_change")
    assert result["source"] == "java"


def test_ticket_routes_to_java_client(enable_java_tools, monkeypatch):
    def fake_ticket(ticket_type, title, payload=None):
        return {"ticket_id": "WO-JAVA001", "message": "ok", "source": "java"}

    monkeypatch.setattr("app.tools.bill_client.fetch_create_ticket", fake_ticket)
    from app.tools.ticket import create_service_ticket

    result = create_service_ticket("due_date_change", "test", {"target_due_day": 15})
    assert result["source"] == "java"


def test_java_client_card_tools_urls(enable_java_tools):
    from app.tools.bill_client import (
        fetch_calculate_installment,
        fetch_card_rules,
        fetch_create_ticket,
    )

    with patch("app.tools.bill_client._get_json") as mock_get, patch(
        "app.tools.bill_client._post_json"
    ) as mock_post:
        mock_get.return_value = {"title": "x"}
        fetch_card_rules("due_date_change")
        assert mock_get.call_args[0][0] == "/api/card-rules/due_date_change"

        mock_get.return_value = {"monthly_payment": 1}
        fetch_calculate_installment(3999, 6)
        assert mock_get.call_args[0][0] == "/api/installments/calculate"

        mock_post.return_value = {"ticket_id": "WO-1"}
        fetch_create_ticket("due_date_change", "title", {"a": 1})
        assert mock_post.call_args[0][0] == "/api/tickets"
