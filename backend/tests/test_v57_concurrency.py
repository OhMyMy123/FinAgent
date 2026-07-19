"""V5.7 — LLM Semaphore + API 限流."""

from __future__ import annotations

import threading
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.concurrency import (
    acquire_llm_slot,
    apply_llm_concurrency_limit,
    check_rate_limit,
    llm_semaphore_stats,
    rate_limit_stats,
    reset_llm_semaphore,
    reset_rate_limiter,
)
from app.concurrency.llm_semaphore import LlmSemaphoreTimeout
from app.config import Settings, merge_eval_overrides, set_eval_overrides
from app.main import app
from app.model_gateway import clear_gateway_cache

import app.config as config_mod



@pytest.fixture(autouse=True)
def _reset_concurrency():
    prev = merge_eval_overrides({})
    reset_llm_semaphore()
    reset_rate_limiter()
    clear_gateway_cache()
    yield
    set_eval_overrides(prev)
    config_mod.settings = Settings()
    reset_llm_semaphore()
    reset_rate_limiter()
    clear_gateway_cache()


def _apply_overrides(overrides: dict) -> None:
    set_eval_overrides(overrides)
    config_mod.settings = Settings()
    reset_llm_semaphore()
    reset_rate_limiter()
    clear_gateway_cache()


def test_semaphore_limits_parallel_slots():
    _apply_overrides(
        {
            "LLM_SEMAPHORE_ENABLED": "true",
            "LLM_SEMAPHORE_LIMIT": "2",
            "LLM_SEMAPHORE_TIMEOUT_SECONDS": "1",
        }
    )
    entered = threading.Event()
    release = threading.Event()
    results: list[str] = []

    def worker(name: str) -> None:
        try:
            with acquire_llm_slot():
                results.append(f"{name}-in")
                entered.set()
                release.wait(timeout=3)
                results.append(f"{name}-out")
        except LlmSemaphoreTimeout:
            results.append(f"{name}-timeout")

    t1 = threading.Thread(target=worker, args=("a",))
    t2 = threading.Thread(target=worker, args=("b",))
    t1.start()
    t2.start()
    assert entered.wait(timeout=2)
    # 第三个应超时（limit=2 且前两个仍占用）
    t3 = threading.Thread(target=worker, args=("c",))
    t3.start()
    t3.join(timeout=3)
    release.set()
    t1.join(timeout=3)
    t2.join(timeout=3)
    assert "c-timeout" in results
    snap = llm_semaphore_stats()
    assert snap["reject_count"] >= 1
    assert snap["limit"] == 2


def test_apply_llm_concurrency_limit_wraps_generate():
    _apply_overrides({"LLM_SEMAPHORE_ENABLED": "true", "LLM_SEMAPHORE_LIMIT": "1"})
    llm = MagicMock()
    llm._finagent_llm_limited = False
    calls = {"n": 0}

    def _generate(*_a, **_k):
        calls["n"] += 1
        return "ok"

    llm._generate = _generate
    wrapped = apply_llm_concurrency_limit(llm)
    assert wrapped._generate() == "ok"
    assert calls["n"] == 1
    assert llm_semaphore_stats()["acquire_count"] >= 1


def test_rate_limit_sliding_window():
    _apply_overrides(
        {
            "RATE_LIMIT_ENABLED": "true",
            "RATE_LIMIT_MAX_REQUESTS": "3",
            "RATE_LIMIT_WINDOW_SECONDS": "60",
        }
    )
    key = "test:user"
    assert check_rate_limit(key, now=1000.0)[0] is True
    assert check_rate_limit(key, now=1001.0)[0] is True
    assert check_rate_limit(key, now=1002.0)[0] is True
    allowed, retry = check_rate_limit(key, now=1003.0)
    assert allowed is False
    assert retry >= 1
    assert rate_limit_stats()["reject_count"] >= 1


def test_chat_returns_429_when_rate_limited():
    _apply_overrides(
        {
            "MOCK_AGENT": "true",
            "RATE_LIMIT_ENABLED": "true",
            "RATE_LIMIT_MAX_REQUESTS": "2",
            "RATE_LIMIT_WINDOW_SECONDS": "60",
            "AUTH_MODE": "none",
            "HITL_ENABLED": "false",
        }
    )
    with TestClient(app) as client:
        r1 = client.post("/api/chat", json={"message": "hello", "session_id": "rl-1"})
        r2 = client.post("/api/chat", json={"message": "hello", "session_id": "rl-2"})
        r3 = client.post("/api/chat", json={"message": "hello", "session_id": "rl-3"})
        assert r1.status_code == 200
        assert r2.status_code == 200
        assert r3.status_code == 429
        body = r3.json()
        assert body["code"] == "rate_limited"
        assert "Retry-After" in r3.headers


def test_health_exposes_v57_fields():
    _apply_overrides(
        {
            "LLM_SEMAPHORE_ENABLED": "true",
            "LLM_SEMAPHORE_LIMIT": "8",
            "RATE_LIMIT_ENABLED": "true",
        }
    )
    with TestClient(app) as client:
        data = client.get("/api/health").json()
        assert data["version"] == "5.7.0"
        assert data["llm_semaphore_enabled"] is True
        assert data["llm_semaphore_limit"] == 8
        assert data["rate_limit_enabled"] is True
        assert "rate_limit_max_requests" in data
