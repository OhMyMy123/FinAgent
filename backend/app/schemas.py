from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000, examples=["查2026-05账单"])
    session_id: Optional[str] = Field(default=None, examples=["demo-session-001"])
    scene: str = Field(
        default="auto",
        description="auto 或 scenes/*.yaml 中的场景 id",
        examples=["auto"],
    )


class BatchChatItem(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: Optional[str] = None
    scene: str = "auto"


class BatchChatRequest(BaseModel):
    items: List[BatchChatItem] = Field(..., min_length=1, max_length=10)


class CitationRecord(BaseModel):
    id: str
    title: str
    category: str = ""


class ToolCallRecord(BaseModel):
    name: str
    args: Dict[str, Any]
    result_summary: str


class ChatResponse(BaseModel):
    session_id: str
    reply: str
    tool_calls: List[ToolCallRecord] = []
    mode: str = Field(description="llm | mock")
    guard_passed: bool = True
    guard_notes: str = ""
    handoff: bool = False
    scene: str = "credit_card"
    citations: List[CitationRecord] = []
    request_id: Optional[str] = Field(default=None, description="V2.5 请求追踪 ID")
    tools_used: List[str] = Field(default_factory=list, description="V2.5 调用的 Tool 名称列表")
    guard_violations: List[str] = Field(default_factory=list, description="V2.5 Guard 违规项结构化列表")
    workflow_id: Optional[str] = Field(default=None, description="V3.3 多 Agent 工作流 ID")
    workflow_name: Optional[str] = Field(default=None, description="V3.3 工作流名称")
    agents_used: List[str] = Field(default_factory=list, description="V3.3 协作 Agent 链路")
    routing_method: Optional[str] = Field(
        default=None,
        description="V4.0 工作流路由方式：none | keyword | llm | keyword_fallback",
    )
    routing_reason: Optional[str] = Field(
        default=None,
        description="V4.0 工作流路由理由（可解释性）",
    )


class BatchChatResponse(BaseModel):
    request_id: str
    results: List[ChatResponse]


class SessionSummary(BaseModel):
    session_id: str
    message_count: int = 0
    last_scene: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class SessionMessageSummary(BaseModel):
    role: str
    content: str


class SessionDetail(BaseModel):
    session_id: str
    message_count: int = 0
    last_scene: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    messages: List[SessionMessageSummary] = []


class SessionDeleteResponse(BaseModel):
    session_id: str
    deleted: bool = True


class CheckpointDetail(BaseModel):
    thread_id: str
    checkpoint_id: Optional[str] = None
    scene: Optional[str] = None
    last_reply: Optional[str] = None
    guard_passed: Optional[bool] = None
    handoff: bool = False
    mode: Optional[str] = None
    updated_at: Optional[str] = None
    values: Dict[str, Any] = Field(default_factory=dict)


class SceneSummary(BaseModel):
    id: str
    name: str
    description: str
    handler: str


class WorkflowSummary(BaseModel):
    id: str
    name: str
    scene: str
    description: str
    agents: List[str] = Field(default_factory=list)


class HealthResponse(BaseModel):
    status: str
    agent_mode: str
    version: str = "4.1.1"
    checkpoint_backend: str = Field(
        default="memory",
        description="LangGraph checkpoint backend: memory | redis",
    )
    message_store_backend: str = Field(
        default="memory",
        description="Agent 多轮消息存储: memory | redis",
    )
    langfuse_enabled: bool = False
    scene_count: int = 0
    api_key_required: bool = False
    java_tool_backend: str = Field(default="local", description="local | http")
    java_tool_base_url: Optional[str] = None
    workflow_count: int = Field(default=0, description="V3.3 已注册多 Agent 工作流数量")
    rag_backend: str = Field(default="keyword", description="V4.1.x 柜员 RAG 后端：keyword | vector | hybrid")
    rag_chunk_count: int = Field(default=0, description="V4.1.0 柜员知识库 chunk 数量")
    rag_vector_ready: bool = Field(default=False, description="V4.1.1 向量索引 JSON 是否已加载")


class ErrorResponse(BaseModel):
    code: str
    message: str
