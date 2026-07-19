import os
from pathlib import Path
from typing import Any, Dict, Optional

try:
    from dotenv import dotenv_values, load_dotenv
except ImportError:
    dotenv_values = None  # type: ignore
    load_dotenv = None  # type: ignore

_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
_FILE_VALUES: Dict[str, Optional[str]] = {}
# Eval/CI 覆盖：优先于 .env 文件与进程环境变量（否则 MOCK_AGENT 等无法盖过 .env）
_EVAL_OVERRIDES: Dict[str, str] = {}

if dotenv_values is not None and _ENV_FILE.is_file():
    _FILE_VALUES = dotenv_values(_ENV_FILE) or {}
if load_dotenv is not None and _ENV_FILE.is_file():
    # 文件值优先；避免系统/父进程 MOCK_AGENT=true 盖掉 backend/.env
    load_dotenv(_ENV_FILE, override=True)


def env_file_path() -> Path:
    return _ENV_FILE


def get_eval_overrides() -> Dict[str, str]:
    return dict(_EVAL_OVERRIDES)


def set_eval_overrides(overrides: Optional[Dict[str, str]] = None) -> None:
    """设置 Eval 覆盖；传 None 或 {} 清空。"""
    global _EVAL_OVERRIDES
    _EVAL_OVERRIDES = {
        str(k): "" if v is None else str(v) for k, v in (overrides or {}).items()
    }


def merge_eval_overrides(overrides: Dict[str, str]) -> Dict[str, str]:
    """合并覆盖并返回合并前快照，便于用例结束后还原。"""
    previous = dict(_EVAL_OVERRIDES)
    _EVAL_OVERRIDES.update(
        {str(k): "" if v is None else str(v) for k, v in overrides.items()}
    )
    return previous


def _file_env(key: str) -> Optional[str]:
    val = _FILE_VALUES.get(key)
    if val is None:
        return None
    text = str(val).strip()
    return text if text else None


def _env_str(key: str, default: str = "") -> str:
    if key in _EVAL_OVERRIDES:
        return _EVAL_OVERRIDES[key]
    from_file = _file_env(key)
    if from_file is not None:
        return from_file
    return os.getenv(key, default)


def _env_bool(key: str, default: bool = False) -> bool:
    if key in _EVAL_OVERRIDES:
        raw = _EVAL_OVERRIDES[key]
    else:
        from_file = _file_env(key)
        raw = from_file if from_file is not None else os.getenv(key, "")
    if raw == "" and default:
        return True
    return str(raw).strip().lower() in ("1", "true", "yes")


class Settings:
    """每次实例化时从 backend/.env（优先）与环境变量读取。"""

    def __init__(self) -> None:
        self.openai_api_key: str = _env_str("OPENAI_API_KEY")
        self.openai_base_url: str = _env_str("OPENAI_BASE_URL", "https://api.openai.com/v1")
        self.openai_model: str = _env_str("OPENAI_MODEL", "gpt-4o-mini")
        self.mock_agent: bool = _env_bool("MOCK_AGENT")

        self.finagent_api_key: str = _env_str("FINAGENT_API_KEY")
        self.java_tool_base_url: str = _env_str("JAVA_TOOL_BASE_URL").strip().rstrip("/")

        self.redis_url: str = _env_str("REDIS_URL")
        self.redis_ttl_seconds: int = int(_env_str("REDIS_TTL_SECONDS", "86400"))

        self.langfuse_public_key: str = _env_str("LANGFUSE_PUBLIC_KEY")
        self.langfuse_secret_key: str = _env_str("LANGFUSE_SECRET_KEY")
        self.langfuse_host: str = _env_str("LANGFUSE_HOST", "https://cloud.langfuse.com")
        self.langfuse_prompt_enabled: bool = _env_bool("LANGFUSE_PROMPT_ENABLED", default=False)
        self.langfuse_score_on_eval: bool = _env_bool("LANGFUSE_SCORE_ON_EVAL", default=False)

        self.rag_backend: str = _env_str("RAG_BACKEND", "keyword").strip().lower() or "keyword"
        self.teller_kb_path: str = _env_str("TELLER_KB_PATH").strip()
        self.rag_chunk_path: str = _env_str("RAG_CHUNK_PATH").strip()
        self.rag_chunk_max_chars: int = int(_env_str("RAG_CHUNK_MAX_CHARS", "480"))
        self.rag_chunk_overlap: int = int(_env_str("RAG_CHUNK_OVERLAP", "48"))
        self.rag_embedding_model: str = _env_str("RAG_EMBEDDING_MODEL").strip()
        self.rag_embeddings_path: str = _env_str("RAG_EMBEDDINGS_PATH").strip()
        self.rag_embedding_provider: str = (
            _env_str("RAG_EMBEDDING_PROVIDER", "auto").strip().lower() or "auto"
        )
        self.rag_vector_store: str = (
            _env_str("RAG_VECTOR_STORE", "json").strip().lower() or "json"
        )
        self.rag_chroma_path: str = _env_str("RAG_CHROMA_PATH").strip()
        self.rag_chroma_collection: str = (
            _env_str("RAG_CHROMA_COLLECTION", "teller_kb").strip() or "teller_kb"
        )
        self.rag_hybrid_rrf_k: int = int(_env_str("RAG_HYBRID_RRF_K", "60"))
        self.rag_vector_min_score: float = float(_env_str("RAG_VECTOR_MIN_SCORE", "0.15"))
        self.rag_rerank_enabled: bool = _env_bool("RAG_RERANK_ENABLED", default=True)
        self.rag_rerank_provider: str = (
            _env_str("RAG_RERANK_PROVIDER", "heuristic").strip().lower() or "heuristic"
        )
        self.rag_rerank_candidate_k: int = int(_env_str("RAG_RERANK_CANDIDATE_K", "6"))
        self.rag_grounding_enabled: bool = _env_bool("RAG_GROUNDING_ENABLED", default=True)
        self.rag_grounding_min_overlap: float = float(
            _env_str("RAG_GROUNDING_MIN_OVERLAP", "0.08")
        )

        # V5.6 — 语义缓存 / Context / Agentic RAG
        self.semantic_cache_enabled: bool = _env_bool("SEMANTIC_CACHE_ENABLED", default=True)
        self.semantic_cache_similarity: float = float(
            _env_str("SEMANTIC_CACHE_SIMILARITY", "0.85")
        )
        self.semantic_cache_ttl_seconds: int = int(_env_str("SEMANTIC_CACHE_TTL_SECONDS", "600"))
        self.semantic_cache_ttl_bill_seconds: int = int(
            _env_str("SEMANTIC_CACHE_TTL_BILL_SECONDS", "600")
        )
        self.semantic_cache_ttl_teller_seconds: int = int(
            _env_str("SEMANTIC_CACHE_TTL_TELLER_SECONDS", "3600")
        )
        self.semantic_cache_max_entries: int = int(
            _env_str("SEMANTIC_CACHE_MAX_ENTRIES", "200")
        )
        self.context_engineering_enabled: bool = _env_bool(
            "CONTEXT_ENGINEERING_ENABLED", default=True
        )
        self.context_max_turns: int = int(_env_str("CONTEXT_MAX_TURNS", "6"))
        self.context_max_tool_chars: int = int(_env_str("CONTEXT_MAX_TOOL_CHARS", "1200"))
        self.agentic_rag_enabled: bool = _env_bool("AGENTIC_RAG_ENABLED", default=True)
        self.agentic_rag_min_score: float = float(_env_str("AGENTIC_RAG_MIN_SCORE", "1.5"))
        self.agentic_rag_max_rewrites: int = int(_env_str("AGENTIC_RAG_MAX_REWRITES", "1"))

        # V5.7 — 高并发基线（LLM Semaphore + API 限流）
        self.llm_semaphore_enabled: bool = _env_bool("LLM_SEMAPHORE_ENABLED", default=True)
        self.llm_semaphore_limit: int = int(_env_str("LLM_SEMAPHORE_LIMIT", "8"))
        self.llm_semaphore_timeout_seconds: float = float(
            _env_str("LLM_SEMAPHORE_TIMEOUT_SECONDS", "30")
        )
        self.rate_limit_enabled: bool = _env_bool("RATE_LIMIT_ENABLED", default=True)
        self.rate_limit_max_requests: int = int(_env_str("RATE_LIMIT_MAX_REQUESTS", "60"))
        self.rate_limit_window_seconds: int = int(
            _env_str("RATE_LIMIT_WINDOW_SECONDS", "60")
        )

        self.jwt_secret: str = _env_str("JWT_SECRET").strip()
        self.jwt_expire_minutes: int = int(_env_str("JWT_EXPIRE_MINUTES", "480"))
        self.auth_mode: str = _env_str("AUTH_MODE", "auto").strip().lower() or "auto"
        self.audit_enabled: bool = _env_bool("AUDIT_ENABLED", default=True)
        self.audit_db_path: str = _env_str("AUDIT_DB_PATH").strip()
        self.hitl_enabled: bool = _env_bool("HITL_ENABLED", default=True)

    @property
    def use_mock_agent(self) -> bool:
        if self.mock_agent:
            return True
        return not bool(self.openai_api_key.strip())

    @property
    def langfuse_enabled(self) -> bool:
        return bool(self.langfuse_public_key.strip() and self.langfuse_secret_key.strip())

    @property
    def api_key_required(self) -> bool:
        return bool(self.finagent_api_key.strip())

    @property
    def jwt_enabled(self) -> bool:
        if self.auth_mode in ("jwt", "jwt+api_key"):
            return True
        if self.auth_mode == "none":
            return False
        return bool(self.jwt_secret)

    @property
    def jwt_secret_resolved(self) -> str:
        if self.jwt_secret:
            return self.jwt_secret
        if self.jwt_enabled:
            return "finagent-dev-jwt-secret-change-me"
        return ""

    @property
    def auth_mode_resolved(self) -> str:
        if self.jwt_enabled and self.api_key_required:
            return "jwt+api_key"
        if self.jwt_enabled:
            return "jwt"
        if self.api_key_required:
            return "api_key"
        return "none"

    @property
    def java_tools_enabled(self) -> bool:
        return bool(self.java_tool_base_url)

    @property
    def rag_embedding_provider_resolved(self) -> str:
        if self.rag_embedding_provider in ("openai", "hash"):
            return self.rag_embedding_provider
        if self.openai_api_key.strip():
            return "openai"
        return "hash"

    @property
    def rag_embedding_model_resolved(self) -> str:
        if self.rag_embedding_model:
            return self.rag_embedding_model
        if "dashscope.aliyuncs.com" in self.openai_base_url:
            return "text-embedding-v3"
        return "text-embedding-3-small"

    @property
    def rag_rerank_provider_resolved(self) -> str:
        if not self.rag_rerank_enabled:
            return "none"
        if self.rag_rerank_provider in ("none", "heuristic"):
            return self.rag_rerank_provider
        return "heuristic"


settings = Settings()
