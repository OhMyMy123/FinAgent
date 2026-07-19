"""V5.4 Langfuse observability tests."""



from __future__ import annotations



from unittest.mock import MagicMock, patch



import pytest

from fastapi.testclient import TestClient



from app.main import app

from app.observability import (

    ascii_safe_id,

    create_score,

    fetch_langfuse_prompt_text,

    observability_health_payload,

    observe_span,

    reset_langfuse_client,

    score_eval_case,

    update_span_output,

)

from app.observability.context import ObservabilityContext, set_observability_context, clear_observability_context

from app.prompts import load_prompt

from app.tracing import build_run_config, get_langchain_callbacks, langfuse_run_metadata





@pytest.fixture(autouse=True)

def _reset_obs():

    reset_langfuse_client()

    clear_observability_context()

    yield

    reset_langfuse_client()

    clear_observability_context()





def test_ascii_safe_id_hashes_non_ascii():

    assert ascii_safe_id("sess-abc") == "sess-abc"

    hashed = ascii_safe_id("会话-中文", prefix="sess_")

    assert hashed is not None

    assert hashed.startswith("sess_")

    assert hashed.isascii()





def test_observe_span_noop_when_disabled(monkeypatch):

    monkeypatch.setattr(

        "app.observability.spans.langfuse_enabled", lambda: False

    )

    with observe_span("t", as_type="tool") as obs:

        assert obs is None

        update_span_output(obs, {"x": 1})





def test_build_run_config_includes_session_metadata():

    set_observability_context(

        ObservabilityContext(

            request_id="req-1",

            session_id="s1",

            user_id="u1",

            scene="credit_card",

            trace_id="a" * 32,

        )

    )

    cfg = build_run_config("s1", scene="credit_card")

    assert "callbacks" in cfg

    assert cfg["metadata"]["langfuse_session_id"] == "s1"

    assert cfg["metadata"]["langfuse_user_id"] == "u1"

    assert "credit_card" in cfg["metadata"]["langfuse_tags"]

    meta = langfuse_run_metadata("s1", "teller")

    assert meta["langfuse_trace_name"] == "finagent-teller"





def test_load_prompt_falls_back_to_yaml():

    rec = load_prompt("teller")

    assert rec.id == "teller"

    assert "langfuse" not in (rec.source_path or "").lower() or rec.template





def test_load_prompt_uses_langfuse_when_available(monkeypatch):

    def _fake_fetch(name, **kwargs):

        return {

            "template": "FROM LANGFUSE {disclaimer}",

            "version": "9",

            "source": "langfuse",

            "name": name,

        }



    monkeypatch.setattr(

        "app.observability.fetch_langfuse_prompt_text", _fake_fetch

    )

    rec = load_prompt("teller")

    assert rec.template.startswith("FROM LANGFUSE")

    assert rec.source_path == "langfuse"

    assert rec.version == "9"





def test_create_score_and_eval_score(monkeypatch):

    client = MagicMock()

    monkeypatch.setattr(

        "app.observability.scores.langfuse_enabled", lambda: True

    )

    monkeypatch.setattr(

        "app.observability.scores.get_langfuse_client", lambda: client

    )

    monkeypatch.setattr(

        "app.observability.scores.langfuse_score_on_eval_enabled", lambda: True

    )

    set_observability_context(

        ObservabilityContext(trace_id="b" * 32, session_id="eval-1")

    )

    assert create_score(name="manual", value=1.0, data_type="NUMERIC")

    assert client.create_score.called

    assert score_eval_case(

        case_id="c1", passed=True, duration_ms=12.5, category="golden"

    )





def test_health_and_score_api(monkeypatch):

    monkeypatch.setattr(

        "app.observability.client.langfuse_enabled", lambda: False

    )

    with TestClient(app) as client:

        h = client.get("/api/health")

        assert h.status_code == 200

        data = h.json()

        assert data["version"] == "5.7.0"

        assert "langfuse_prompt_enabled" in data

        assert "langfuse_score_on_eval" in data

        assert "langfuse_tracing_ready" in data



        r = client.post("/api/observability/score", json={"name": "x", "value": 1})

        # JWT 开启时未登�?401；已登录�?admin 403；无 keys �?503

        assert r.status_code in (401, 403, 503, 200)





def test_observability_health_payload_shape():

    payload = observability_health_payload()

    assert set(payload.keys()) >= {

        "langfuse_enabled",

        "langfuse_prompt_enabled",

        "langfuse_score_on_eval",

        "langfuse_tracing_ready",

    }





def test_trace_chat_request_does_not_raise(monkeypatch):

    """Regression: propagate_attributes is a module fn, not Langfuse method."""

    from app.observability.context import trace_chat_request



    class FakeClient:

        def start_as_current_observation(self, **kwargs):

            from contextlib import nullcontext



            return nullcontext()



    monkeypatch.setattr(

        "app.observability.context.langfuse_enabled", lambda: True

    )

    monkeypatch.setattr(

        "app.observability.context.get_langfuse_client", lambda: FakeClient()

    )

    monkeypatch.setattr(

        "app.observability.context.create_trace_id", lambda seed=None: "a" * 32

    )

    monkeypatch.setattr(

        "app.observability.context.flush_langfuse", lambda: None

    )



    with trace_chat_request(

        request_id="r1",

        session_id="s1",

        scene="teller",

        user_id="u1",

        username="teller",

    ) as ctx:

        assert ctx is not None

        assert ctx.trace_id == "a" * 32

