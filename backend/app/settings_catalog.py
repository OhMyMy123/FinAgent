"""V5.0+ — 可管理配置项元数据（备注 / 类型 / 下拉选项）。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Literal, Optional

FieldKind = Literal["text", "secret", "bool", "choice", "number"]


@dataclass
class SettingField:
    key: str
    label: str
    group: str
    description: str
    kind: FieldKind = "text"
    choices: List[str] = field(default_factory=list)
    default: str = ""


# 分组顺序即前端展示顺序
SETTING_FIELDS: List[SettingField] = [
    # —— LLM ——
    SettingField(
        "OPENAI_API_KEY",
        "LLM API Key",
        "LLM",
        "OpenAI 兼容接口密钥（通义/DeepSeek/OpenAI 等）",
        "secret",
    ),
    SettingField(
        "OPENAI_BASE_URL",
        "LLM Base URL",
        "LLM",
        "兼容 API 地址，例如百炼 https://dashscope.aliyuncs.com/compatible-mode/v1",
        "text",
        default="https://api.openai.com/v1",
    ),
    SettingField(
        "OPENAI_MODEL",
        "对话模型",
        "LLM",
        "聊天用模型名，如 qwen-max / gpt-4o-mini",
        "text",
        default="gpt-4o-mini",
    ),
    SettingField(
        "MOCK_AGENT",
        "强制 Mock Agent",
        "LLM",
        "true=强制规则 Mock；false=有 API Key 时走真实 LLM",
        "bool",
        choices=["true", "false"],
        default="false",
    ),
    # —— 鉴权 ——
    SettingField(
        "JWT_SECRET",
        "JWT 密钥",
        "鉴权",
        "用户登录签发 Token 的密钥，生产环境务必更换",
        "secret",
    ),
    SettingField(
        "AUTH_MODE",
        "鉴权模式",
        "鉴权",
        "jwt / none / api_key / jwt+api_key / auto",
        "choice",
        choices=["jwt", "none", "api_key", "jwt+api_key", "auto"],
        default="auto",
    ),
    SettingField(
        "JWT_EXPIRE_MINUTES",
        "JWT 过期分钟",
        "鉴权",
        "登录 Token 有效期（分钟）",
        "number",
        default="480",
    ),
    SettingField(
        "FINAGENT_API_KEY",
        "平台 API Key",
        "鉴权",
        "可选服务级 Bearer Key，可与 JWT 并存",
        "secret",
    ),
    # —— 外部服务 ——
    SettingField(
        "JAVA_TOOL_BASE_URL",
        "Java Tool 地址",
        "外部服务",
        "配置后账单/分期等走 Java；留空则用本地 JSON Mock",
        "text",
        default="",
    ),
    SettingField(
        "REDIS_URL",
        "Redis URL",
        "外部服务",
        "会话/Checkpoint；留空则内存。Checkpoint 需 Redis Stack",
        "text",
        default="",
    ),
    SettingField(
        "REDIS_TTL_SECONDS",
        "Redis TTL 秒",
        "外部服务",
        "会话消息在 Redis 中的过期时间",
        "number",
        default="86400",
    ),
    # —— RAG ——
    SettingField(
        "RAG_BACKEND",
        "RAG 后端",
        "RAG",
        "keyword / vector / hybrid（推荐 hybrid）",
        "choice",
        choices=["keyword", "vector", "hybrid"],
        default="keyword",
    ),
    SettingField(
        "RAG_VECTOR_STORE",
        "向量存储",
        "RAG",
        "json=本地 embeddings 文件；chroma=持久化向量库",
        "choice",
        choices=["json", "chroma"],
        default="json",
    ),
    SettingField(
        "RAG_EMBEDDING_PROVIDER",
        "Embedding 提供方",
        "RAG",
        "openai=调用兼容 Embedding API；hash=离线伪向量；auto=有 Key 用 openai",
        "choice",
        choices=["auto", "openai", "hash"],
        default="auto",
    ),
    SettingField(
        "RAG_EMBEDDING_MODEL",
        "Embedding 模型",
        "RAG",
        "如 text-embedding-v3（百炼）或 text-embedding-3-small",
        "text",
        default="",
    ),
    SettingField(
        "RAG_CHUNK_PATH",
        "Chunk 索引路径",
        "RAG",
        "相对 backend/；scale 语料用 teller_kb_scale_chunks.json",
        "text",
        default="",
    ),
    SettingField(
        "RAG_EMBEDDINGS_PATH",
        "Embeddings 路径",
        "RAG",
        "json store 时的向量文件路径",
        "text",
        default="",
    ),
    SettingField(
        "RAG_CHROMA_PATH",
        "Chroma 目录",
        "RAG",
        "RAG_VECTOR_STORE=chroma 时使用；scale 语料用 app/data/chroma_teller_scale",
        "text",
        default="app/data/chroma_teller_scale",
    ),
    SettingField(
        "RAG_CHROMA_COLLECTION",
        "Chroma Collection",
        "RAG",
        "Chroma 集合名；scale 语料用 teller_kb_scale",
        "text",
        default="teller_kb_scale",
    ),
    SettingField(
        "RAG_HYBRID_RRF_K",
        "Hybrid RRF K",
        "RAG",
        "keyword+vector 融合常数，默认 60",
        "number",
        default="60",
    ),
    SettingField(
        "RAG_VECTOR_MIN_SCORE",
        "向量最低分",
        "RAG",
        "低于此分可回退 keyword，默认 0.15",
        "number",
        default="0.15",
    ),
    SettingField(
        "RAG_RERANK_ENABLED",
        "启用 Rerank",
        "RAG",
        "是否对召回结果做启发式精排",
        "bool",
        choices=["true", "false"],
        default="true",
    ),
    SettingField(
        "RAG_GROUNDING_ENABLED",
        "启用 Grounding",
        "RAG",
        "柜员回复是否校验硬性表述锚定检索 chunk",
        "bool",
        choices=["true", "false"],
        default="true",
    ),
    # —— V5.6 缓存 / Context / Agentic ——
    SettingField(
        "SEMANTIC_CACHE_ENABLED",
        "启用语义缓存",
        "性能",
        "同义问命中缓存（按用户+场景隔离）",
        "bool",
        choices=["true", "false"],
        default="true",
    ),
    SettingField(
        "SEMANTIC_CACHE_SIMILARITY",
        "缓存相似度阈值",
        "性能",
        "cosine 相似度达到该值才命中，默认 0.92",
        "number",
        default="0.92",
    ),
    SettingField(
        "CONTEXT_ENGINEERING_ENABLED",
        "启用上下文工程",
        "性能",
        "多轮裁剪与 Tool 结果截断",
        "bool",
        choices=["true", "false"],
        default="true",
    ),
    SettingField(
        "CONTEXT_MAX_TURNS",
        "上下文最大轮数",
        "性能",
        "送入 LLM 的最近对话轮数",
        "number",
        default="6",
    ),
    SettingField(
        "AGENTIC_RAG_ENABLED",
        "启用 Agentic RAG",
        "RAG",
        "检索过差时 rewrite 再查一次",
        "bool",
        choices=["true", "false"],
        default="true",
    ),
    # —— V5.7 并发 / 限流 ——
    SettingField(
        "LLM_SEMAPHORE_ENABLED",
        "启用 LLM 并发槽位",
        "性能",
        "限制同时调用模型的数量，保护下游",
        "bool",
        choices=["true", "false"],
        default="true",
    ),
    SettingField(
        "LLM_SEMAPHORE_LIMIT",
        "LLM 并发上限",
        "性能",
        "同时占用的最大 LLM 调用数",
        "number",
        default="8",
    ),
    SettingField(
        "RATE_LIMIT_ENABLED",
        "启用 API 限流",
        "性能",
        "对 /api/chat* 滑动窗口限流",
        "bool",
        choices=["true", "false"],
        default="true",
    ),
    SettingField(
        "RATE_LIMIT_MAX_REQUESTS",
        "限流窗口请求数",
        "性能",
        "窗口内允许的最大 chat 请求数",
        "number",
        default="60",
    ),
    SettingField(
        "RATE_LIMIT_WINDOW_SECONDS",
        "限流窗口秒数",
        "性能",
        "滑动窗口长度（秒）",
        "number",
        default="60",
    ),
    # —— 治理 ——
    SettingField(
        "AUDIT_ENABLED",
        "启用审计",
        "治理",
        "登录/对话/ACL/Tool 写入 SQLite",
        "bool",
        choices=["true", "false"],
        default="true",
    ),
    SettingField(
        "HITL_ENABLED",
        "启用 HITL",
        "治理",
        "高风险 Tool 二次确认",
        "bool",
        choices=["true", "false"],
        default="true",
    ),
    # —— 可观测 ——
    SettingField(
        "LANGFUSE_PUBLIC_KEY",
        "Langfuse Public Key",
        "可观测",
        "可选；与 Secret 同时配置后启用 Tracing",
        "secret",
    ),
    SettingField(
        "LANGFUSE_SECRET_KEY",
        "Langfuse Secret Key",
        "可观测",
        "可选",
        "secret",
    ),
    SettingField(
        "LANGFUSE_HOST",
        "Langfuse Host",
        "可观测",
        "默认 https://cloud.langfuse.com",
        "text",
        default="https://cloud.langfuse.com",
    ),
    SettingField(
        "LANGFUSE_PROMPT_ENABLED",
        "Langfuse Prompt",
        "可观测",
        "true 时优先从 Langfuse 拉取 Prompt，失败回退本地 YAML（V5.1）",
        "bool",
        choices=["true", "false"],
        default="false",
    ),
    SettingField(
        "LANGFUSE_SCORE_ON_EVAL",
        "Langfuse Score on Eval",
        "可观测",
        "true 时 Golden/Eval 结果自动写入 Langfuse Score",
        "bool",
        choices=["true", "false"],
        default="false",
    ),
]


def fields_by_key() -> Dict[str, SettingField]:
    return {f.key: f for f in SETTING_FIELDS}


def catalog_payload() -> List[Dict[str, Any]]:
    return [asdict(f) for f in SETTING_FIELDS]


def render_env_file(values: Dict[str, str]) -> str:
    """按分组生成带备注的 .env 文本。"""
    lines: List[str] = [
        "# FinAgent backend/.env — 可由 Admin 配置页保存生成",
        "# 修改后部分项需重启进程才完全生效；保存时会热加载 Settings",
        "",
    ]
    current_group: Optional[str] = None
    for field in SETTING_FIELDS:
        if field.group != current_group:
            current_group = field.group
            lines.append(f"# ========== {current_group} ==========")
        lines.append(f"# {field.label} — {field.description}")
        raw = values.get(field.key, field.default)
        if raw is None:
            raw = field.default
        lines.append(f"{field.key}={raw}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
