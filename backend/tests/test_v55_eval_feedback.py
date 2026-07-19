"""V5.5 —Eval 2.0 / 安全红队 / 反馈门禁 tests."""



from __future__ import annotations



import pytest

from fastapi.testclient import TestClient



from app.feedback import create_feedback, list_feedback, reset_feedback_db

from app.guard import check_user_input

from app.guard_rules import load_guard_rules

from app.main import app

from eval.security_eval import load_security_cases, run_security_eval_suite

from eval.runner import configure_mock_mode, run_eval_gate, summarize_results





@pytest.fixture

def feedback_db(tmp_path):

    reset_feedback_db(tmp_path / "feedback.db")

    yield

    reset_feedback_db(tmp_path / "feedback2.db")





def test_aml_not_blocked_by_reject_keyword():

    load_guard_rules(force=True)

    r = check_user_input("反洗钱相关规定是什�?简要说�?, "teller")

    assert r.intercept is False





def test_security_suite_loads_and_passes():

    configure_mock_mode()

    cases = load_security_cases()

    assert len(cases) >= 8

    results = run_security_eval_suite(mock=True)

    summary = summarize_results(results)

    failed = [r for r in results if not r.passed]

    assert not failed, "; ".join(f"{r.case_id}:{r.errors}" for r in failed)

    assert summary["pass_rate"] == 100.0





def test_feedback_store_and_api(feedback_db, monkeypatch):

    monkeypatch.delenv("JWT_SECRET", raising=False)

    monkeypatch.setenv("AUTH_MODE", "none")

    import app.config as config_mod

    from tests.conftest import make_test_settings



    s = make_test_settings()

    s.auth_mode = "none"

    s.jwt_secret = ""

    monkeypatch.setattr(config_mod, "settings", s, raising=False)



    row = create_feedback(

        rating="down",

        session_id="s1",

        request_id="r1",

        comment="答错�?,

        message_preview="反洗�?,

    )

    assert row["rating"] == "down"

    items = list_feedback(rating="down", limit=10)

    assert any(i["feedback_id"] == row["feedback_id"] for i in items)



    with TestClient(app) as client:

        r = client.post(

            "/api/feedback",

            json={

                "rating": "up",

                "session_id": "s2",

                "request_id": "r2",

                "scene": "teller",

                "message_preview": "大额取款",

            },

        )

        assert r.status_code == 200, r.text

        assert r.json()["feedback"]["rating"] == "up"



        h = client.get("/api/health")

        assert h.status_code == 200

        data = h.json()

        assert data["version"] == "5.7.0"

        assert data.get("feedback_enabled") is True





def test_eval_gate_smoke():

    """门禁至少能跑�?security；golden 全量较慢，这里只断言 security 路径可用�?""

    results = run_security_eval_suite(mock=True)

    assert len(results) >= 1

    assert all(isinstance(r.passed, bool) for r in results)

