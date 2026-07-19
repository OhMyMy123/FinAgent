import json
import logging
from contextlib import contextmanager
from typing import AsyncIterator, Iterator, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from app.agent import aiter_agent_stream, run_agent
from app.user_auth import (
    assert_route_access,
    authenticate_user,
    list_allowed_tools,
    require_auth,
    set_current_tool_user,
    clear_current_tool_user,
    tool_acl_enabled,
)
from app.hitl.context import clear_hitl_context, set_hitl_context
from app.hitl.rules import hitl_enabled as hitl_feature_enabled
from app.hitl.service import resolve_confirmation
from app.audit.context import clear_audit_context, set_audit_context
from app.audit.recorder import (
    audit_enabled,
    init_audit_from_settings,
    list_audit_events,
    record_acl_session_denied,
    record_auth_login,
    record_chat_request,
    record_chat_response,
)
from app.user_auth.jwt_tokens import create_access_token
from app.user_auth.models import CurrentUser
from app.checkpoint import checkpoint_backend, message_store_backend
from app.concurrency import RateLimitMiddleware
import app.config as config_mod
from app.orchestrator import get_orchestrator_checkpoint
from app.platform import build_platform_chat_response, new_request_id
from app.scene_registry import list_scene_summaries, load_scenes
from app.rag.retriever import (
    chroma_index_ready_status,
    chunk_count as rag_chunk_count,
    vector_index_ready_status,
)
from app.workflows import list_workflow_summaries, load_workflows, workflow_count
from app.schemas import (
    AuditEventItem,
    AuditEventsResponse,
    BatchChatRequest,
    BatchChatResponse,
    ChatConfirmRequest,
    ChatRequest,
    ChatResponse,
    CheckpointDetail,
    ErrorResponse,
    FeedbackItem,
    FeedbackListResponse,
    FeedbackRequest,
    FeedbackResponse,
    HealthResponse,
    LoginRequest,
    LoginResponse,
    PromptCatalogResponse,
    ModelCatalogResponse,
    McpToolsResponse,
    SettingsListResponse,
    SettingsUpdateRequest,
    SceneSummary,
    WorkflowSummary,
    SessionDeleteResponse,
    SessionDetail,
    SessionSummary,
    UserProfile,
)
from app.session_store import (
    clear_session,
    get_session_detail,
    list_sessions,
    session_exists,
    user_can_access_session,
)

logger = logging.getLogger(__name__)

app = FastAPI(
    title="FinAgent API",
    description=(
        "金融智能客服 Agent — V5.7 高并发基线（压测 + 限流）\n\n"
        "## 鉴权\n"
        "- Demo：未配置鉴权时放行\n"
        "- `FINAGENT_API_KEY`：服务级 Bearer API Key\n"
        "- `JWT_SECRET` / `AUTH_MODE=jwt`：用户登录 `POST /api/auth/login` 获取 JWT\n\n"
        "## 错误码\n"
        "| HTTP | code | 说明 |\n"
        "|------|------|------|\n"
        "| 401 | unauthorized | 缺少 Bearer Token |\n"
        "| 401 | invalid_token | JWT 无效或过期 |\n"
        "| 403 | scene_forbidden | 角色无权访问该场景 |\n"
        "| 403 | tool_forbidden | 角色无权调用该 Tool |\n"
        "| 403 | session_forbidden | 无权访问他人会话 |\n"
        "| 404 | session_not_found | 会话不存在 |\n"
        "| 422 | validation_error | 请求体校验失败 |\n"
        "| 429 | rate_limited | V5.7 请求过于频繁 |\n"
    ),
    version="5.7.0",
    openapi_tags=[
        {"name": "system", "description": "健康检查"},
        {"name": "auth", "description": "V4.2 用户登录 / JWT"},
        {"name": "prompts", "description": "V5.1 Prompt 目录"},
        {"name": "models", "description": "V5.2 Model Gateway"},
        {"name": "mcp", "description": "V5.3 MCP Server"},
        {"name": "observability", "description": "V5.4 Langfuse Trace / Score"},
        {"name": "feedback", "description": "V5.5 用户反馈（👍👎）"},
        {"name": "audit", "description": "V4.4 审计日志（admin）"},
        {"name": "hitl", "description": "V4.5 人工确认 / 转人工"},
        {"name": "chat", "description": "对话（同步 / 流式 / 批量）"},
        {"name": "sessions", "description": "会话管理"},
        {"name": "checkpoints", "description": "LangGraph 线程 Checkpoint（V3.2）"},
        {"name": "workflows", "description": "多 Agent 工作流 LangGraph 节点（V3.4）"},
        {"name": "scenes", "description": "场景插件"},
    ],
)

app.add_middleware(RateLimitMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8888",
        "http://127.0.0.1:8888",
        "http://localhost:4173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException):
    if isinstance(exc.detail, dict) and "code" in exc.detail:
        return JSONResponse(status_code=exc.status_code, content=exc.detail)
    return JSONResponse(
        status_code=exc.status_code,
        content={"code": "error", "message": str(exc.detail)},
    )


@app.on_event("startup")
def _load_scene_plugins():
    load_scenes()
    load_workflows()
    init_audit_from_settings()
    mode = "mock" if config_mod.settings.use_mock_agent else "llm"
    logger.info(
        "FinAgent agent_mode=%s mock_agent=%s openai_configured=%s env_file=%s",
        mode,
        config_mod.settings.mock_agent,
        bool(config_mod.settings.openai_api_key.strip()),
        config_mod.env_file_path(),
    )


def _is_admin(user: CurrentUser) -> bool:
    return user.role == "admin"


def _ensure_session_access(session_id: Optional[str], user: CurrentUser) -> None:
    if not session_id or not session_exists(session_id):
        return
    if user_can_access_session(session_id, user.user_id, is_admin=_is_admin(user)):
        return
    record_acl_session_denied(user, session_id)
    raise HTTPException(
        status_code=403,
        detail={"code": "session_forbidden", "message": "无权访问该会话"},
    )


@contextmanager
def _audit_context(
    user: CurrentUser,
    request_id: str,
    session_id: Optional[str],
    scene: str,
) -> Iterator[None]:
    set_audit_context(
        request_id=request_id,
        session_id=session_id,
        scene=scene,
        user=user,
    )
    set_hitl_context(session_id=session_id, scene=scene)
    try:
        yield
    finally:
        clear_audit_context()
        clear_hitl_context()


@contextmanager
def _chat_runtime_context(
    user: CurrentUser,
    request_id: str,
    session_id: Optional[str],
    scene: str,
) -> Iterator[None]:
    from app.observability import trace_chat_request

    with _audit_context(user, request_id, session_id, scene):
        with trace_chat_request(
            request_id=request_id,
            session_id=session_id,
            scene=scene,
            user_id=None if user.auth_method == "anonymous" else user.user_id,
            username=user.username,
        ):
            if user.auth_method == "anonymous":
                yield
                return
            set_current_tool_user(user)
            try:
                yield
            finally:
                clear_current_tool_user()


@contextmanager
def _tool_acl_context(user: CurrentUser) -> Iterator[None]:
    """V4.3 — 在对话请求生命周期内注入 Tool ACL 用户上下文。"""
    if user.auth_method == "anonymous":
        yield
        return
    set_current_tool_user(user)
    try:
        yield
    finally:
        clear_current_tool_user()


@app.get("/api/health", response_model=HealthResponse, tags=["system"])
def health():
    mode = "mock" if config_mod.settings.use_mock_agent else "llm"
    java_enabled = config_mod.settings.java_tools_enabled
    java_backend = "http" if java_enabled else "local"
    corpus_ready = False
    corpus_ok = 0
    corpus_failed = 0
    try:
        from app.rag.corpus_ingest import DEFAULT_MANIFEST_PATH

        if DEFAULT_MANIFEST_PATH.is_file():
            import json

            with DEFAULT_MANIFEST_PATH.open(encoding="utf-8") as f:
                manifest = json.load(f)
            summary = manifest.get("summary") or {}
            corpus_ready = True
            corpus_ok = int(summary.get("documents_ok") or 0)
            corpus_failed = int(summary.get("documents_failed") or 0)
    except Exception:  # noqa: BLE001
        pass
    from app.prompts import list_prompt_catalog
    from app.model_gateway import gateway_health_payload
    from app.mcp import mcp_tool_count
    from app.observability import observability_health_payload

    gw = gateway_health_payload()
    obs = observability_health_payload()
    from app.cache.semantic_cache import cache_stats
    from app.concurrency import llm_semaphore_health_payload, rate_limit_health_payload

    cache = cache_stats()
    sem = llm_semaphore_health_payload()
    rl = rate_limit_health_payload()
    return HealthResponse(
        status="ok",
        agent_mode=mode,
        mock_agent=config_mod.settings.mock_agent,
        openai_configured=bool(config_mod.settings.openai_api_key.strip()),
        checkpoint_backend=checkpoint_backend(),
        message_store_backend=message_store_backend(),
        langfuse_enabled=config_mod.settings.langfuse_enabled,
        langfuse_prompt_enabled=obs["langfuse_prompt_enabled"],
        langfuse_score_on_eval=obs["langfuse_score_on_eval"],
        langfuse_tracing_ready=obs["langfuse_tracing_ready"],
        scene_count=len(load_scenes()),
        api_key_required=config_mod.settings.api_key_required,
        java_tool_backend=java_backend,
        java_tool_base_url=config_mod.settings.java_tool_base_url if java_enabled else None,
        workflow_count=workflow_count(),
        rag_backend=config_mod.settings.rag_backend,
        rag_chunk_count=rag_chunk_count(),
        rag_vector_store=config_mod.settings.rag_vector_store,
        rag_vector_ready=vector_index_ready_status(),
        rag_chroma_ready=chroma_index_ready_status(),
        rag_rerank_enabled=config_mod.settings.rag_rerank_enabled,
        rag_rerank_provider=config_mod.settings.rag_rerank_provider_resolved,
        rag_grounding_enabled=config_mod.settings.rag_grounding_enabled,
        rag_grounding_min_overlap=config_mod.settings.rag_grounding_min_overlap,
        auth_mode=config_mod.settings.auth_mode_resolved,
        jwt_enabled=config_mod.settings.jwt_enabled,
        tool_acl_enabled=config_mod.settings.jwt_enabled,
        audit_enabled=audit_enabled(),
        hitl_enabled=hitl_feature_enabled(),
        corpus_ingest_ready=corpus_ready,
        corpus_documents_ok=corpus_ok,
        corpus_documents_failed=corpus_failed,
        prompt_catalog_count=len(list_prompt_catalog()),
        model_gateway_enabled=gw["model_gateway_enabled"],
        model_gateway_version=gw["model_gateway_version"],
        model_roles=gw["model_roles"],
        model_max_retries=gw["model_max_retries"],
        model_retry_count=gw["model_retry_count"],
        model_failover_count=gw["model_failover_count"],
        model_last_role=gw["model_last_role"],
        model_last_model=gw["model_last_model"],
        mcp_server_ready=True,
        mcp_tool_count=mcp_tool_count(),
        feedback_enabled=True,
        eval_gate_suites="golden,security",
        semantic_cache_enabled=config_mod.settings.semantic_cache_enabled,
        context_engineering_enabled=config_mod.settings.context_engineering_enabled,
        agentic_rag_enabled=config_mod.settings.agentic_rag_enabled,
        semantic_cache_hits=int(cache.get("hits") or 0),
        semantic_cache_misses=int(cache.get("misses") or 0),
        llm_semaphore_enabled=bool(sem["llm_semaphore_enabled"]),
        llm_semaphore_limit=int(sem["llm_semaphore_limit"]),
        llm_semaphore_in_flight=int(sem["llm_semaphore_in_flight"]),
        llm_semaphore_acquire_count=int(sem["llm_semaphore_acquire_count"]),
        llm_semaphore_wait_count=int(sem["llm_semaphore_wait_count"]),
        llm_semaphore_reject_count=int(sem["llm_semaphore_reject_count"]),
        rate_limit_enabled=bool(rl["rate_limit_enabled"]),
        rate_limit_max_requests=int(rl["rate_limit_max_requests"]),
        rate_limit_window_seconds=int(rl["rate_limit_window_seconds"]),
        rate_limit_allow_count=int(rl["rate_limit_allow_count"]),
        rate_limit_reject_count=int(rl["rate_limit_reject_count"]),
    )


@app.get("/api/prompts", response_model=PromptCatalogResponse, tags=["prompts"])
def list_prompts_api():
    """V5.1 — 列出已加载 Prompt 目录（id / version / 描述）。"""
    from app.prompts import list_prompt_catalog
    from app.schemas import PromptCatalogItem

    items = [PromptCatalogItem(**row) for row in list_prompt_catalog()]
    return PromptCatalogResponse(count=len(items), items=items)


@app.get("/api/models", response_model=ModelCatalogResponse, tags=["models"])
def list_models_api():
    """V5.2 — Model Gateway 角色与统计。"""
    from app.model_gateway import (
        get_gateway_config,
        gateway_stats,
        list_model_roles,
    )
    from app.schemas import ModelRoleItem

    cfg = get_gateway_config()
    items = [ModelRoleItem(**row) for row in list_model_roles()]
    return ModelCatalogResponse(
        version=cfg.version,
        max_retries=cfg.max_retries,
        backoff_seconds=cfg.backoff_seconds,
        count=len(items),
        items=items,
        stats=gateway_stats().snapshot(),
    )


@app.get("/api/mcp/tools", response_model=McpToolsResponse, tags=["mcp"])
def list_mcp_tools_api():
    """V5.3 — MCP 对外暴露的 Tool 白名单（均走 invoke_tool）。"""
    from app.mcp import list_mcp_tools
    from app.schemas import McpToolItem

    rows = list_mcp_tools()
    items = [McpToolItem(**row) for row in rows]
    return McpToolsResponse(
        count=len(items),
        transport="stdio",
        entrypoint="python -m app.mcp",
        items=items,
    )


@app.post(
    "/api/observability/score",
    tags=["observability"],
    dependencies=[Depends(require_auth)],
    responses={403: {"model": ErrorResponse, "description": "仅 admin"}},
)
def create_observability_score(
    body: dict,
    user: CurrentUser = Depends(require_auth),
):
    """V5.4 — 手动向 Langfuse 写入 Score（admin）。"""
    if not _is_admin(user):
        raise HTTPException(
            status_code=403,
            detail={"code": "score_forbidden", "message": "仅 admin 可写入 Score"},
        )
    from app.observability import create_score, langfuse_enabled

    if not langfuse_enabled():
        raise HTTPException(
            status_code=503,
            detail={"code": "langfuse_disabled", "message": "未配置 Langfuse keys"},
        )
    name = str(body.get("name") or "").strip()
    if not name:
        raise HTTPException(
            status_code=400,
            detail={"code": "invalid_score", "message": "name 必填"},
        )
    if "value" not in body:
        raise HTTPException(
            status_code=400,
            detail={"code": "invalid_score", "message": "value 必填"},
        )
    ok = create_score(
        name=name,
        value=body["value"],
        trace_id=body.get("trace_id"),
        session_id=body.get("session_id"),
        comment=body.get("comment"),
        data_type=body.get("data_type"),
        metadata=body.get("metadata") if isinstance(body.get("metadata"), dict) else None,
    )
    return {"ok": ok, "name": name}


@app.post(
    "/api/feedback",
    response_model=FeedbackResponse,
    tags=["feedback"],
    dependencies=[Depends(require_auth)],
)
def submit_feedback(body: FeedbackRequest, user: CurrentUser = Depends(require_auth)):
    """V5.5 — 对话反馈（👍/👎），供回流 badcase / golden。"""
    from app.feedback import create_feedback

    try:
        row = create_feedback(
            rating=body.rating,
            session_id=body.session_id,
            request_id=body.request_id,
            user_id=None if user.auth_method == "anonymous" else user.user_id,
            username=user.username,
            scene=body.scene,
            comment=body.comment,
            message_preview=body.message_preview,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": "invalid_feedback", "message": str(exc)},
        ) from exc
    return FeedbackResponse(ok=True, feedback=FeedbackItem(**row))


@app.get(
    "/api/feedback",
    response_model=FeedbackListResponse,
    tags=["feedback"],
    dependencies=[Depends(require_auth)],
    responses={403: {"model": ErrorResponse, "description": "仅 admin"}},
)
def list_feedback_api(
    user: CurrentUser = Depends(require_auth),
    rating: Optional[str] = None,
    session_id: Optional[str] = None,
    limit: int = 50,
):
    """V5.5 — admin 查看反馈列表。"""
    if not _is_admin(user):
        raise HTTPException(
            status_code=403,
            detail={"code": "feedback_forbidden", "message": "仅 admin 可查询反馈"},
        )
    from app.feedback import list_feedback

    rows = list_feedback(rating=rating, session_id=session_id, limit=limit)
    items = [FeedbackItem(**row) for row in rows]
    return FeedbackListResponse(count=len(items), items=items)


@app.post("/api/auth/login", response_model=LoginResponse, tags=["auth"])
def login(body: LoginRequest):
    if not config_mod.settings.jwt_enabled:
        raise HTTPException(
            status_code=503,
            detail={"code": "jwt_disabled", "message": "JWT 鉴权未启用，请配置 JWT_SECRET 或 AUTH_MODE=jwt"},
        )
    user = authenticate_user(body.username, body.password)
    if user is None:
        record_auth_login(None, success=False, username=body.username)
        raise HTTPException(
            status_code=401,
            detail={"code": "invalid_credentials", "message": "用户名或密码错误"},
        )
    token = create_access_token(user)
    record_auth_login(user, success=True, username=body.username)
    return LoginResponse(
        access_token=token,
        expires_in=config_mod.settings.jwt_expire_minutes * 60,
        user=user.to_public_dict(),
    )


@app.get("/api/auth/me", response_model=UserProfile, tags=["auth"])
def auth_me(user: CurrentUser = Depends(require_auth)):
    return UserProfile(**user.to_public_dict())


@app.get("/api/auth/tools", tags=["auth"], dependencies=[Depends(require_auth)])
def auth_tools(user: CurrentUser = Depends(require_auth)):
    return {
        "role": user.role,
        "tool_acl_enabled": config_mod.settings.jwt_enabled and user.auth_method != "anonymous",
        "allowed_tools": list_allowed_tools(user),
    }


@app.get(
    "/api/audit/events",
    response_model=AuditEventsResponse,
    tags=["audit"],
    dependencies=[Depends(require_auth)],
    responses={403: {"model": ErrorResponse, "description": "仅 admin 可查询审计日志"}},
)
def audit_events_api(
    user: CurrentUser = Depends(require_auth),
    user_id: Optional[str] = None,
    session_id: Optional[str] = None,
    request_id: Optional[str] = None,
    event_type: Optional[str] = None,
    limit: int = 50,
):
    if not _is_admin(user):
        raise HTTPException(
            status_code=403,
            detail={"code": "audit_forbidden", "message": "仅 admin 可查询审计日志"},
        )
    if not audit_enabled():
        return AuditEventsResponse(audit_enabled=False, count=0, events=[])
    events = list_audit_events(
        user_id=user_id,
        session_id=session_id,
        request_id=request_id,
        event_type=event_type,
        limit=limit,
    )
    items = [AuditEventItem(**item) for item in events]
    return AuditEventsResponse(audit_enabled=True, count=len(items), events=items)


@app.get(
    "/api/admin/settings",
    response_model=SettingsListResponse,
    tags=["admin"],
    dependencies=[Depends(require_auth)],
    responses={403: {"model": ErrorResponse, "description": "仅 admin"}},
)
def admin_list_settings(user: CurrentUser = Depends(require_auth)):
    if not _is_admin(user):
        raise HTTPException(
            status_code=403,
            detail={"code": "settings_forbidden", "message": "仅 admin 可查看配置"},
        )
    from app.settings_admin import list_settings_for_admin

    return SettingsListResponse(**list_settings_for_admin())


@app.put(
    "/api/admin/settings",
    response_model=SettingsListResponse,
    tags=["admin"],
    dependencies=[Depends(require_auth)],
    responses={403: {"model": ErrorResponse, "description": "仅 admin"}},
)
def admin_update_settings(
    body: SettingsUpdateRequest,
    user: CurrentUser = Depends(require_auth),
):
    if not _is_admin(user):
        raise HTTPException(
            status_code=403,
            detail={"code": "settings_forbidden", "message": "仅 admin 可修改配置"},
        )
    from app.settings_admin import apply_settings_updates

    try:
        data = apply_settings_updates(body.updates or {})
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": "settings_invalid", "message": str(exc)},
        ) from exc
    return SettingsListResponse(**data)


@app.get(
    "/api/scenes",
    response_model=List[SceneSummary],
    tags=["scenes"],
    dependencies=[Depends(require_auth)],
)
def list_scenes_api():
    return [SceneSummary(**item) for item in list_scene_summaries()]


@app.get(
    "/api/workflows",
    response_model=List[WorkflowSummary],
    tags=["workflows"],
    dependencies=[Depends(require_auth)],
)
def list_workflows_api():
    return [WorkflowSummary(**item) for item in list_workflow_summaries()]


@app.post(
    "/api/chat",
    response_model=ChatResponse,
    tags=["chat"],
    dependencies=[Depends(require_auth)],
    responses={
        401: {"model": ErrorResponse, "description": "未授权"},
        403: {"model": ErrorResponse, "description": "场景或会话无权限"},
    },
)
def chat(body: ChatRequest, user: CurrentUser = Depends(require_auth)):
    scene = assert_route_access(user, body.message, body.scene)
    _ensure_session_access(body.session_id, user)
    request_id = new_request_id()
    with _chat_runtime_context(user, request_id, body.session_id, scene):
        record_chat_request(user, body.message, scene, request_id, body.session_id)
        raw = run_agent(
            body.message,
            body.session_id,
            scene=scene,
            user_id=user.user_id if user.auth_method != "anonymous" else None,
        )
        payload = build_platform_chat_response(raw, request_id)
        record_chat_response(user, payload, request_id)
    return ChatResponse(**payload)


@app.post(
    "/api/chat/batch",
    response_model=BatchChatResponse,
    tags=["chat"],
    dependencies=[Depends(require_auth)],
)
def chat_batch(body: BatchChatRequest, user: CurrentUser = Depends(require_auth)):
    batch_id = new_request_id()
    results: List[ChatResponse] = []
    uid = user.user_id if user.auth_method != "anonymous" else None
    for item in body.items:
        scene = assert_route_access(user, item.message, item.scene)
        _ensure_session_access(item.session_id, user)
        item_request_id = f"{batch_id}:{len(results)}"
        with _chat_runtime_context(user, item_request_id, item.session_id, scene):
            record_chat_request(user, item.message, scene, item_request_id, item.session_id)
            raw = run_agent(item.message, item.session_id, scene=scene, user_id=uid)
            payload = build_platform_chat_response(raw, item_request_id)
            record_chat_response(user, payload, item_request_id)
        results.append(ChatResponse(**payload))
    return BatchChatResponse(request_id=batch_id, results=results)


@app.post(
    "/api/chat/stream",
    tags=["chat"],
    dependencies=[Depends(require_auth)],
)
async def chat_stream(body: ChatRequest, user: CurrentUser = Depends(require_auth)):
    scene = assert_route_access(user, body.message, body.scene)
    _ensure_session_access(body.session_id, user)
    request_id = new_request_id()
    uid = user.user_id if user.auth_method != "anonymous" else None

    async def event_generator() -> AsyncIterator[str]:
        yield ": stream-open\n\n"
        yield f"data: {json.dumps({'type': 'request', 'request_id': request_id}, ensure_ascii=False)}\n\n"
        try:
            with _chat_runtime_context(user, request_id, body.session_id, scene):
                record_chat_request(user, body.message, scene, request_id, body.session_id)
                async for event in aiter_agent_stream(
                    body.message,
                    body.session_id,
                    scene=scene,
                    user_id=uid,
                ):
                    if event.get("type") == "done":
                        raw = {
                            "session_id": event.get("session_id") or body.session_id or "",
                            "reply": event.get("reply", ""),
                            "tool_calls": event.get("tool_calls") or [],
                            "mode": event.get("mode", "mock"),
                            "guard_passed": event.get("guard_passed", True),
                            "guard_notes": event.get("guard_notes", ""),
                            "handoff": event.get("handoff", False),
                            "handoff_ticket_id": event.get("handoff_ticket_id"),
                            "scene": event.get("scene", "credit_card"),
                            "citations": event.get("citations") or [],
                            "workflow_id": event.get("workflow_id"),
                            "workflow_name": event.get("workflow_name"),
                            "agents_used": event.get("agents_used") or [],
                            "routing_method": event.get("routing_method"),
                            "routing_reason": event.get("routing_reason"),
                            "awaiting_confirmation": event.get("awaiting_confirmation", False),
                            "pending_action": event.get("pending_action"),
                        }
                        enriched = build_platform_chat_response(raw, request_id)
                        record_chat_response(user, enriched, request_id)
                        event = {**event, **enriched}
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except Exception as exc:
            logger.exception("chat stream failed")
            err = {
                "type": "error",
                "message": str(exc),
                "request_id": request_id,
            }
            yield f"data: {json.dumps(err, ensure_ascii=False)}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream; charset=utf-8",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "X-Request-Id": request_id,
        },
    )


@app.post(
    "/api/chat/confirm",
    response_model=ChatResponse,
    tags=["hitl"],
    dependencies=[Depends(require_auth)],
    responses={
        403: {"model": ErrorResponse, "description": "会话无权限"},
        404: {"model": ErrorResponse, "description": "确认单不存在"},
    },
)
def chat_confirm(body: ChatConfirmRequest, user: CurrentUser = Depends(require_auth)):
    _ensure_session_access(body.session_id, user)
    request_id = new_request_id()
    scene = "auto"
    with _chat_runtime_context(user, request_id, body.session_id, scene):
        try:
            from app.hitl.store import get_pending

            pending = get_pending(body.confirmation_id)
            if pending and pending.scene:
                set_hitl_context(session_id=body.session_id, scene=pending.scene)
            raw = resolve_confirmation(
                body.session_id,
                body.confirmation_id,
                body.approved,
                user=user if user.auth_method != "anonymous" else None,
            )
        except ValueError as exc:
            code = str(exc)
            if code == "confirmation_not_found":
                raise HTTPException(
                    status_code=404,
                    detail={"code": code, "message": "确认单不存在或已过期"},
                ) from exc
            if code == "confirmation_session_mismatch":
                raise HTTPException(
                    status_code=403,
                    detail={"code": code, "message": "确认单与会话不匹配"},
                ) from exc
            raise
        payload = build_platform_chat_response(raw, request_id)
        record_chat_response(user, payload, request_id)
    return ChatResponse(**payload)


@app.get(
    "/api/sessions",
    response_model=List[SessionSummary],
    tags=["sessions"],
    dependencies=[Depends(require_auth)],
)
def list_sessions_api(user: CurrentUser = Depends(require_auth)):
    items = list_sessions(
        user_id=None if _is_admin(user) else user.user_id,
        is_admin=_is_admin(user),
    )
    return [SessionSummary(**item) for item in items]


@app.get(
    "/api/sessions/{session_id}",
    response_model=SessionDetail,
    tags=["sessions"],
    dependencies=[Depends(require_auth)],
    responses={404: {"model": ErrorResponse, "description": "会话不存在"}},
)
def get_session_api(session_id: str, user: CurrentUser = Depends(require_auth)):
    detail = get_session_detail(
        session_id,
        user_id=user.user_id,
        is_admin=_is_admin(user),
    )
    if detail is None:
        if session_exists(session_id) and not user_can_access_session(
            session_id, user.user_id, is_admin=_is_admin(user)
        ):
            record_acl_session_denied(user, session_id)
            raise HTTPException(
                status_code=403,
                detail={"code": "session_forbidden", "message": "无权访问该会话"},
            )
        raise HTTPException(
            status_code=404,
            detail={"code": "session_not_found", "message": f"会话不存在: {session_id}"},
        )
    return SessionDetail(**detail)


@app.delete(
    "/api/sessions/{session_id}",
    response_model=SessionDeleteResponse,
    tags=["sessions"],
    dependencies=[Depends(require_auth)],
    responses={404: {"model": ErrorResponse, "description": "会话不存在"}},
)
def delete_session_api(session_id: str, user: CurrentUser = Depends(require_auth)):
    detail = get_session_detail(
        session_id,
        user_id=user.user_id,
        is_admin=_is_admin(user),
    )
    if detail is None:
        if session_exists(session_id) and not user_can_access_session(
            session_id, user.user_id, is_admin=_is_admin(user)
        ):
            record_acl_session_denied(user, session_id)
            raise HTTPException(
                status_code=403,
                detail={"code": "session_forbidden", "message": "无权访问该会话"},
            )
        raise HTTPException(
            status_code=404,
            detail={"code": "session_not_found", "message": f"会话不存在: {session_id}"},
        )
    clear_session(session_id)
    return SessionDeleteResponse(session_id=session_id, deleted=True)


@app.get(
    "/api/checkpoints/{session_id}",
    response_model=CheckpointDetail,
    tags=["checkpoints"],
    dependencies=[Depends(require_auth)],
    responses={404: {"model": ErrorResponse, "description": "Checkpoint 不存在"}},
)
def get_checkpoint_api(session_id: str, user: CurrentUser = Depends(require_auth)):
    _ensure_session_access(session_id, user)
    detail = get_orchestrator_checkpoint(session_id)
    if detail is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "checkpoint_not_found",
                "message": f"LangGraph checkpoint 不存在: {session_id}",
            },
        )
    return CheckpointDetail(**detail)
