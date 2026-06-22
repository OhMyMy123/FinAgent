import json
from typing import AsyncIterator, List

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from app.agent import aiter_agent_stream, run_agent
from app.auth import require_api_key
from app.checkpoint import checkpoint_backend, message_store_backend
import app.config as config_mod
from app.orchestrator import get_orchestrator_checkpoint
from app.platform import build_platform_chat_response, new_request_id
from app.scene_registry import list_scene_summaries, load_scenes
from app.rag.retriever import chunk_count as rag_chunk_count
from app.rag.retriever import vector_index_ready
from app.workflows import list_workflow_summaries, load_workflows, workflow_count
from app.schemas import (
    BatchChatRequest,
    BatchChatResponse,
    ChatRequest,
    ChatResponse,
    CheckpointDetail,
    ErrorResponse,
    HealthResponse,
    SceneSummary,
    WorkflowSummary,
    SessionDeleteResponse,
    SessionDetail,
    SessionSummary,
)
from app.session_store import clear_session, get_session_detail, list_sessions

app = FastAPI(
    title="FinAgent API",
    description=(
        "金融智能客服 Agent — V4.1.1 柜员 RAG 向量检索 + V4.0 路由可观测\n\n"
        "## 鉴权\n"
        "配置环境变量 `FINAGENT_API_KEY` 后，除 `/api/health` 外需在请求头携带：\n"
        "`Authorization: Bearer <your-api-key>`\n\n"
        "## 错误码\n"
        "| HTTP | code | 说明 |\n"
        "|------|------|------|\n"
        "| 401 | unauthorized | 缺少 Bearer Token |\n"
        "| 401 | invalid_api_key | API Key 无效 |\n"
        "| 404 | session_not_found | 会话不存在 |\n"
        "| 422 | validation_error | 请求体校验失败 |\n"
    ),
    version="4.1.1",
    openapi_tags=[
        {"name": "system", "description": "健康检查"},
        {"name": "chat", "description": "对话（同步 / 流式 / 批量）"},
        {"name": "sessions", "description": "会话管理"},
        {"name": "checkpoints", "description": "LangGraph 线程 Checkpoint（V3.2）"},
        {"name": "workflows", "description": "多 Agent 工作流 LangGraph 节点（V3.4）"},
        {"name": "scenes", "description": "场景插件"},
    ],
)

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


@app.get("/api/health", response_model=HealthResponse, tags=["system"])
def health():
    mode = "mock" if config_mod.settings.use_mock_agent else "llm"
    java_enabled = config_mod.settings.java_tools_enabled
    java_backend = "http" if java_enabled else "local"
    return HealthResponse(
        status="ok",
        agent_mode=mode,
        checkpoint_backend=checkpoint_backend(),
        message_store_backend=message_store_backend(),
        langfuse_enabled=config_mod.settings.langfuse_enabled,
        scene_count=len(load_scenes()),
        api_key_required=config_mod.settings.api_key_required,
        java_tool_backend=java_backend,
        java_tool_base_url=config_mod.settings.java_tool_base_url if java_enabled else None,
        workflow_count=workflow_count(),
        rag_backend=config_mod.settings.rag_backend,
        rag_chunk_count=rag_chunk_count(),
        rag_vector_ready=vector_index_ready(),
    )


@app.get(
    "/api/scenes",
    response_model=List[SceneSummary],
    tags=["scenes"],
    dependencies=[Depends(require_api_key)],
)
def list_scenes_api():
    return [SceneSummary(**item) for item in list_scene_summaries()]


@app.get(
    "/api/workflows",
    response_model=List[WorkflowSummary],
    tags=["workflows"],
    dependencies=[Depends(require_api_key)],
)
def list_workflows_api():
    return [WorkflowSummary(**item) for item in list_workflow_summaries()]


@app.post(
    "/api/chat",
    response_model=ChatResponse,
    tags=["chat"],
    dependencies=[Depends(require_api_key)],
    responses={
        401: {"model": ErrorResponse, "description": "未授权"},
    },
)
def chat(body: ChatRequest):
    request_id = new_request_id()
    raw = run_agent(body.message, body.session_id, scene=body.scene)
    return ChatResponse(**build_platform_chat_response(raw, request_id))


@app.post(
    "/api/chat/batch",
    response_model=BatchChatResponse,
    tags=["chat"],
    dependencies=[Depends(require_api_key)],
)
def chat_batch(body: BatchChatRequest):
    batch_id = new_request_id()
    results: List[ChatResponse] = []
    for item in body.items:
        raw = run_agent(item.message, item.session_id, scene=item.scene)
        item_request_id = f"{batch_id}:{len(results)}"
        results.append(ChatResponse(**build_platform_chat_response(raw, item_request_id)))
    return BatchChatResponse(request_id=batch_id, results=results)


@app.post(
    "/api/chat/stream",
    tags=["chat"],
    dependencies=[Depends(require_api_key)],
)
async def chat_stream(body: ChatRequest):
    request_id = new_request_id()

    async def event_generator() -> AsyncIterator[str]:
        yield ": stream-open\n\n"
        yield f"data: {json.dumps({'type': 'request', 'request_id': request_id}, ensure_ascii=False)}\n\n"
        async for event in aiter_agent_stream(body.message, body.session_id, scene=body.scene):
            if event.get("type") == "done":
                raw = {
                    "session_id": event.get("session_id") or body.session_id or "",
                    "reply": event.get("reply", ""),
                    "tool_calls": event.get("tool_calls") or [],
                    "mode": event.get("mode", "mock"),
                    "guard_passed": event.get("guard_passed", True),
                    "guard_notes": event.get("guard_notes", ""),
                    "handoff": event.get("handoff", False),
                    "scene": event.get("scene", "credit_card"),
                    "citations": event.get("citations") or [],
                    "workflow_id": event.get("workflow_id"),
                    "workflow_name": event.get("workflow_name"),
                    "agents_used": event.get("agents_used") or [],
                    "routing_method": event.get("routing_method"),
                    "routing_reason": event.get("routing_reason"),
                }
                enriched = build_platform_chat_response(raw, request_id)
                event = {**event, **enriched}
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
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


@app.get(
    "/api/sessions",
    response_model=List[SessionSummary],
    tags=["sessions"],
    dependencies=[Depends(require_api_key)],
)
def list_sessions_api():
    return [SessionSummary(**item) for item in list_sessions()]


@app.get(
    "/api/sessions/{session_id}",
    response_model=SessionDetail,
    tags=["sessions"],
    dependencies=[Depends(require_api_key)],
    responses={404: {"model": ErrorResponse, "description": "会话不存在"}},
)
def get_session_api(session_id: str):
    detail = get_session_detail(session_id)
    if detail is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "session_not_found", "message": f"会话不存在: {session_id}"},
        )
    return SessionDetail(**detail)


@app.delete(
    "/api/sessions/{session_id}",
    response_model=SessionDeleteResponse,
    tags=["sessions"],
    dependencies=[Depends(require_api_key)],
    responses={404: {"model": ErrorResponse, "description": "会话不存在"}},
)
def delete_session_api(session_id: str):
    detail = get_session_detail(session_id)
    if detail is None:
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
    dependencies=[Depends(require_api_key)],
    responses={404: {"model": ErrorResponse, "description": "Checkpoint 不存在"}},
)
def get_checkpoint_api(session_id: str):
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
