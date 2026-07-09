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
    doc_id: str = Field(default="", description="V4.1.3 源文档 ID")
    chunk_id: str = Field(default="", description="V4.1.3 chunk 级引用 ID")
    score: Optional[float] = Field(default=None, description="V4.1.3 检索相关度分数")
    retrieval_method: str = Field(default="", description="V4.1.3 该 chunk 的检索方式")
    snippet: str = Field(default="", description="V4.1.3 引用片段摘要")


class ToolCallRecord(BaseModel):
    name: str
    args: Dict[str, Any]
    result_summary: str
    rag_meta: Optional[Dict[str, Any]] = Field(
        default=None,
        description="V4.1.3 RAG Tool 结构化元数据（backend/method/chunk_ids）",
    )
    denied: bool = Field(default=False, description="V4.3 Tool ACL 拒绝调用")
    pending: bool = Field(default=False, description="V4.5 HITL 待确认或已取消")


class PendingActionRecord(BaseModel):
    confirmation_id: str
    tool_name: str
    args: Dict[str, Any] = Field(default_factory=dict)
    message: str = ""
    scene: Optional[str] = None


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
    awaiting_confirmation: bool = Field(default=False, description="V4.5 是否等待用户确认高风险操作")
    pending_action: Optional[PendingActionRecord] = Field(default=None, description="V4.5 待确认操作")
    handoff_ticket_id: Optional[str] = Field(default=None, description="V4.5 转人工自动工单号")


class ChatConfirmRequest(BaseModel):
    session_id: str = Field(..., min_length=1)
    confirmation_id: str = Field(..., min_length=1)
    approved: bool = Field(..., description="true=确认执行，false=取消")


class BatchChatResponse(BaseModel):
    request_id: str
    results: List[ChatResponse]


class SessionSummary(BaseModel):
    session_id: str
    message_count: int = 0
    last_scene: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    user_id: Optional[str] = Field(default=None, description="V4.2 会话归属用户")


class SessionMessageSummary(BaseModel):
    role: str
    content: str


class SessionDetail(BaseModel):
    session_id: str
    message_count: int = 0
    last_scene: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    user_id: Optional[str] = Field(default=None, description="V4.2 会话归属用户")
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
    version: str = "4.5.0"
    mock_agent: bool = Field(default=False, description="MOCK_AGENT 是否强制 Mock")
    openai_configured: bool = Field(default=False, description="是否已从 .env 配置 OPENAI_API_KEY")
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
    rag_vector_ready: bool = Field(default=False, description="V4.1.x 当前 vector store 是否就绪")
    rag_vector_store: str = Field(default="json", description="V4.1.2 向量存储：json | chroma")
    rag_chroma_ready: bool = Field(default=False, description="V4.1.2 Chroma 索引是否已加载")
    rag_rerank_enabled: bool = Field(default=True, description="V4.1.5 是否启用 RAG rerank")
    rag_rerank_provider: str = Field(default="heuristic", description="V4.1.5 rerank provider")
    rag_grounding_enabled: bool = Field(default=True, description="V4.1.6 是否启用 RAG Grounding Guard")
    rag_grounding_min_overlap: float = Field(default=0.08, description="V4.1.6 Grounding 最低重叠率")
    auth_mode: str = Field(default="none", description="V4.2 鉴权模式：none | api_key | jwt | jwt+api_key")
    jwt_enabled: bool = Field(default=False, description="V4.2 是否启用 JWT 用户级鉴权")
    tool_acl_enabled: bool = Field(default=False, description="V4.3 JWT 模式下是否启用 Tool ACL")
    audit_enabled: bool = Field(default=True, description="V4.4 是否启用审计日志")
    hitl_enabled: bool = Field(default=True, description="V4.5 是否启用 Human-in-the-loop")


class AuditEventItem(BaseModel):
    event_id: str
    timestamp: str
    event_type: str
    outcome: str
    request_id: Optional[str] = None
    user_id: Optional[str] = None
    username: Optional[str] = None
    role: Optional[str] = None
    session_id: Optional[str] = None
    scene: Optional[str] = None
    resolved_scene: Optional[str] = None
    tool_name: Optional[str] = None
    message_preview: Optional[str] = None
    detail: Dict[str, Any] = Field(default_factory=dict)


class AuditEventsResponse(BaseModel):
    audit_enabled: bool = True
    count: int = 0
    events: List[AuditEventItem] = Field(default_factory=list)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: Dict[str, Any]


class UserProfile(BaseModel):
    user_id: str
    username: str
    role: str
    display_name: str = ""
    auth_method: str = "jwt"


class ErrorResponse(BaseModel):
    code: str
    message: str
