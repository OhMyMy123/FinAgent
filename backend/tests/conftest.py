"""共享 pytest fixtures。"""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.session_store import clear_session


def make_test_settings():
    """测试用 Settings：关闭 .env 中的 Java Tool URL，避免连不上 8080。"""
    import app.config as config_mod

    s = config_mod.Settings()
    s.java_tool_base_url = ""
    # 默认关限流，避免全量用例共享进程窗口互相踩 429；V5.7 用例自行打开
    s.rate_limit_enabled = False
    return s


@pytest.fixture(autouse=True)
def isolate_test_env(monkeypatch, request):
    """默认关闭 Java Tool / Redis，避免 .env 导致测试连不上外部服务。"""
    if "enable_java_tools" in request.fixturenames:
        return
    monkeypatch.delenv("JAVA_TOOL_BASE_URL", raising=False)
    monkeypatch.delenv("REDIS_URL", raising=False)
    import app.config as config_mod
    from app.checkpoint import reset_langgraph_checkpointer
    from app.concurrency import reset_llm_semaphore, reset_rate_limiter
    from app.orchestrator import reset_orchestrator_graph

    # backend/.env 中 JAVA_TOOL_BASE_URL 会通过 dotenv 文件优先加载，测试需显式关闭
    test_settings = make_test_settings()
    monkeypatch.setattr(config_mod, "settings", test_settings, raising=False)
    reset_rate_limiter()
    reset_llm_semaphore()
    reset_langgraph_checkpointer()
    reset_orchestrator_graph()
    from app.workflows.runner import reset_workflow_graph

    reset_workflow_graph()
    from app.rag.retriever import clear_rag_cache

    clear_rag_cache()


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def mock_mode(monkeypatch):
    """强制 Mock Agent，不依赖 OPENAI_API_KEY。"""
    monkeypatch.setenv("OPENAI_API_KEY", "")
    monkeypatch.setenv("MOCK_AGENT", "true")
    import app.agents.credit_card as cc_mod
    import app.agents.teller as teller_mod
    import app.config as config_mod
    from app.workflows.workflow_llm import clear_workflow_llm_cache

    s = make_test_settings()
    monkeypatch.setattr(config_mod, "settings", s, raising=False)
    monkeypatch.setattr(cc_mod, "settings", s, raising=False)
    monkeypatch.setattr(teller_mod, "settings", s, raising=False)
    clear_workflow_llm_cache()
    from app.workflows.llm_router import clear_workflow_router_llm_cache

    clear_workflow_router_llm_cache()
    from app.workflows.runner import reset_workflow_graph
    from app.orchestrator import reset_orchestrator_graph

    reset_workflow_graph()
    reset_orchestrator_graph()
    from app.rag.retriever import clear_rag_cache

    clear_rag_cache()
    if hasattr(cc_mod, "_get_llm_agent"):
        cc_mod._get_llm_agent.cache_clear()
    if hasattr(teller_mod, "_get_llm_agent"):
        teller_mod._get_llm_agent.cache_clear()
    return s


@pytest.fixture
def clean_eval_sessions():
    """清理 YAML eval 可能使用的 session。"""
    ids = [
        "eval-mt-ref",
        "eval-mt-foreign",
        "api-sync-bill",
        "api-stream-bill",
        "api-stream-handoff",
        "eval-wf-anomaly",
        "eval-wf-installment",
        "eval-wf-due-date",
        "eval-wf-stream",
    ]
    yield
    for sid in ids:
        clear_session(sid)
