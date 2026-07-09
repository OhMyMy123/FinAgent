"""V4.1.6 — 柜员 RAG Grounding Guard 测试"""

import json

import pytest

from app.guard import validate_scene_reply
from app.guard_rules import load_guard_rules
from app.rag.citations import parse_kb_tool_payload
from app.rag.grounding_guard import (
    build_grounded_teller_reply,
    compute_grounding_overlap,
    extract_hard_claims,
    validate_rag_grounding,
)
from app.schemas import ToolCallRecord
from app.tools.kbase import search_teller_knowledge


def _kb_tool_call(query: str = "大额取款", top_k: int = 2) -> ToolCallRecord:
    raw = json.dumps(search_teller_knowledge(query, top_k), ensure_ascii=False)
    _, rag_meta = parse_kb_tool_payload(raw)
    return ToolCallRecord(
        name="search_teller_knowledge",
        args={"query": query, "top_k": top_k},
        result_summary="命中知识库",
        rag_meta=rag_meta,
    )


def test_extract_hard_claims_finds_amount_and_days():
    claims = extract_hard_claims("需提前 3 天预约，单笔超过 5 万元")
    assert "3 天" in claims
    assert any("5" in c and "万" in c for c in claims)


def test_compute_grounding_overlap_high_when_reply_matches_corpus():
    corpus = "个人单笔或当日累计取款超过 5 万元（含）需提前 1 个工作日预约。"
    reply = "大额取款超过 5 万元需提前 1 个工作日预约。【来源：大额取款预约】"
    overlap = compute_grounding_overlap(reply, corpus)
    assert overlap >= 0.08


def test_validate_rag_grounding_rejects_unsupported_hard_claim():
    tc = _kb_tool_call()
    citations, _ = parse_kb_tool_payload(
        json.dumps(search_teller_knowledge("大额取款", 2), ensure_ascii=False)
    )
    bad_reply = (
        "大额取款需提前 3 天预约，金额 10 万元即可。【来源：大额取款预约】"
        "以上内容来自内部业务手册"
    )
    result = validate_rag_grounding(
        bad_reply,
        [tc],
        citations,
        disclaimer="以上内容来自内部业务手册",
    )
    assert result.passed is False
    assert any("未支持" in v or "重叠" in v for v in result.violations)
    assert "1 个工作日" in result.safe_reply or "5 万元" in result.safe_reply


def test_validate_rag_grounding_rejects_citation_chunk_mismatch():
    tc = _kb_tool_call("大额取款")
    wrong_citations = [{"chunk_id": "kb_002#0", "title": "信用卡挂失", "snippet": "挂失"}]
    reply = "挂失即时生效。【来源：信用卡挂失】以上内容来自内部业务手册"
    result = validate_rag_grounding(reply, [tc], wrong_citations)
    assert result.passed is False
    assert any("不一致" in v for v in result.violations)


def test_build_grounded_teller_reply_uses_top_chunk():
    tc = _kb_tool_call()
    citations, _ = parse_kb_tool_payload(
        json.dumps(search_teller_knowledge("大额取款", 2), ensure_ascii=False)
    )
    reply = build_grounded_teller_reply(
        [tc],
        citations,
        "以上内容来自内部业务手册",
    )
    assert "【来源：大额取款预约】" in reply
    assert "1 个工作日" in reply


def test_validate_scene_reply_applies_grounding_for_teller(monkeypatch):
    monkeypatch.setenv("RAG_GROUNDING_ENABLED", "true")
    import app.config as config_mod
    from tests.conftest import make_test_settings

    monkeypatch.setattr(config_mod, "settings", make_test_settings(), raising=False)
    load_guard_rules(force=True)

    tc = _kb_tool_call()
    citations, _ = parse_kb_tool_payload(
        json.dumps(search_teller_knowledge("大额取款", 2), ensure_ascii=False)
    )
    hallucinated = (
        "请客户提前 3 天电话预约，携带户口本即可。【来源：大额取款预约】"
        "以上内容来自内部业务手册"
    )
    result = validate_scene_reply(
        hallucinated,
        "teller",
        tool_calls=[tc],
        citations=citations,
    )
    assert result.passed is False
    assert "Grounding" in result.notes
    assert "1 个工作日" in result.reply or "5 万元" in result.reply


def test_grounding_disabled_skips_validation(monkeypatch):
    monkeypatch.setenv("RAG_GROUNDING_ENABLED", "false")
    import app.config as config_mod
    from tests.conftest import make_test_settings

    monkeypatch.setattr(config_mod, "settings", make_test_settings(), raising=False)

    tc = _kb_tool_call()
    bad_reply = "需提前 99 天预约。【来源：x】"
    result = validate_rag_grounding(bad_reply, [tc], [])
    assert result.passed is True


def test_health_exposes_grounding():
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    data = client.get("/api/health").json()
    assert data["version"] == "4.5.0"
    assert data["rag_grounding_enabled"] is True
    assert data["rag_grounding_min_overlap"] == pytest.approx(0.08)
