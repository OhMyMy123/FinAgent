"""V4.1.7 �?RAG Recall 基线测试"""

from __future__ import annotations

import json

import pytest

from eval.rag_baseline import (
    DEFAULT_BASELINE_PROFILES,
    apply_rag_baseline_profile,
    run_rag_baseline_suite,
    summarize_baseline,
    write_baseline_reports,
)


def test_default_baseline_profiles_defined():
    ids = [p["id"] for p in DEFAULT_BASELINE_PROFILES]
    assert ids == ["keyword", "keyword_rerank", "hybrid", "hybrid_rerank"]


def test_apply_rag_baseline_profile_updates_settings(mock_mode):
    import app.config as config_mod

    apply_rag_baseline_profile(DEFAULT_BASELINE_PROFILES[0])
    assert config_mod.settings.rag_backend == "keyword"
    assert config_mod.settings.rag_rerank_enabled is False

    apply_rag_baseline_profile(DEFAULT_BASELINE_PROFILES[-1])
    assert config_mod.settings.rag_backend == "hybrid"
    assert config_mod.settings.rag_rerank_enabled is True


def test_run_rag_baseline_single_profile(mock_mode):
    profiles = run_rag_baseline_suite(profile_ids=["hybrid_rerank"], mock=True)
    assert len(profiles) == 1
    item = profiles[0]
    assert item.profile_id == "hybrid_rerank"
    assert item.metrics["retrieval_pass_rate"] == 100.0
    assert item.metrics["precision_at_1_pass_rate"] == 100.0
    assert len(item.results) == 12


def test_run_rag_baseline_all_profiles(mock_mode):
    profiles = run_rag_baseline_suite(mock=True)
    assert len(profiles) == len(DEFAULT_BASELINE_PROFILES)
    summary = summarize_baseline(profiles)
    assert summary["profile_count"] == 4
    assert summary["query_count_per_profile"] == 12
    recommended = next(r for r in summary["profiles"] if r["profile_id"] == "hybrid_rerank")
    assert recommended["recall_pass_rate"] == 100.0


def test_write_baseline_reports(tmp_path, mock_mode):
    profiles = run_rag_baseline_suite(profile_ids=["keyword", "hybrid_rerank"], mock=True)
    paths = write_baseline_reports(profiles, tmp_path)
    assert paths["json"].exists()
    assert paths["markdown"].exists()
    data = json.loads(paths["json"].read_text(encoding="utf-8"))
    assert data["version"] == "4.3.0"
    assert len(data["profiles"]) == 2
    md = paths["markdown"].read_text(encoding="utf-8")
    assert "Hybrid + Rerank" in md
    assert "Recall@K pass" in md


def test_health_version_417():
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    assert client.get("/api/health").json()["version"] == "4.3.0"
