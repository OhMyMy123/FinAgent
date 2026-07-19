"""V5.1 Prompt loader / catalog tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.prompts import (
    PromptNotFoundError,
    clear_prompt_cache,
    get_workflow_agent_prompt,
    list_prompt_catalog,
    load_prompt,
    render_prompt,
)


@pytest.fixture(autouse=True)
def _clear_cache():
    clear_prompt_cache()
    yield
    clear_prompt_cache()


def test_load_teller_and_credit_card_prompts():
    teller = load_prompt("teller")
    assert teller.version == "1.0.0"
    assert "search_teller_knowledge" in teller.template

    cc = load_prompt("credit_card", version="1.0.0")
    text = cc.render(default_month="2026-05")
    assert "2026-05" in text
    assert "get_bill_summary" in text


def test_version_mismatch_raises():
    with pytest.raises(PromptNotFoundError):
        load_prompt("teller", version="9.9.9")


def test_workflow_agent_prompts_from_catalog():
    text = get_workflow_agent_prompt("bill_fetcher")
    assert "bill_fetcher" in text
    report = get_workflow_agent_prompt("report_writer")
    assert "report_writer" in report


def test_router_prompt_loaded():
    text = render_prompt("workflow_router")
    assert "workflow_id" in text
    assert "JSON" in text


def test_catalog_lists_dotted_agents():
    items = list_prompt_catalog()
    ids = {i["id"] for i in items}
    assert "teller" in ids
    assert "credit_card" in ids
    assert "workflow_router" in ids
    assert "workflow_agents.bill_fetcher" in ids
    assert len(items) >= 12


def test_health_and_prompts_api():
    with TestClient(app) as client:
        h = client.get("/api/health")
        assert h.status_code == 200
        data = h.json()
        assert data["version"] == "5.7.0"
        assert data["prompt_catalog_count"] >= 12

        r = client.get("/api/prompts")
        assert r.status_code == 200
        body = r.json()
        assert body["count"] == len(body["items"])
        assert any(i["id"] == "teller" for i in body["items"])
