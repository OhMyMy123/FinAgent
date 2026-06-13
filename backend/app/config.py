import os



try:

    from dotenv import load_dotenv

    load_dotenv()

except ImportError:

    pass





class Settings:

    """每次实例化时从环境变量读取（便于测试切换 Mock/LLM）。"""



    def __init__(self) -> None:

        self.openai_api_key: str = os.getenv("OPENAI_API_KEY", "")

        self.openai_base_url: str = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")

        self.openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

        self.mock_agent: bool = os.getenv("MOCK_AGENT", "").lower() in ("1", "true", "yes")

        # V2.5 — 平台 API Key（可选，不配则 Demo 模式无需鉴权）
        self.finagent_api_key: str = os.getenv("FINAGENT_API_KEY", "")

        # V3.1 — Java Tool HTTP 服务（可选，不配则本地 JSON）
        self.java_tool_base_url: str = os.getenv("JAVA_TOOL_BASE_URL", "").strip().rstrip("/")



        # V1 — Redis 会话（可选）

        self.redis_url: str = os.getenv("REDIS_URL", "")

        self.redis_ttl_seconds: int = int(os.getenv("REDIS_TTL_SECONDS", "86400"))



        # V1 — Langfuse 追踪（可选）

        self.langfuse_public_key: str = os.getenv("LANGFUSE_PUBLIC_KEY", "")

        self.langfuse_secret_key: str = os.getenv("LANGFUSE_SECRET_KEY", "")

        self.langfuse_host: str = os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com")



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
    def java_tools_enabled(self) -> bool:
        return bool(self.java_tool_base_url)





settings = Settings()

