"""V5.2 — Model Gateway: pin models, retry, failover, multi-role routing."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import yaml
from langchain_core.messages import BaseMessage
from langchain_openai import ChatOpenAI

import app.config as config_mod

logger = logging.getLogger(__name__)

MODELS_YAML = Path(__file__).resolve().parents[2] / "models.yaml"

# Errors that warrant retry / failover (string match; keep vendor-agnostic)
_RETRY_MARKERS = (
    "429",
    "rate limit",
    "timeout",
    "timed out",
    "503",
    "502",
    "500",
    "524",
    "529",
    "overloaded",
    "temporarily unavailable",
    "connection error",
    "connecterror",
    "service unavailable",
    "internal server error",
    "gateway",
)


@dataclass
class RoleConfig:
    name: str
    model: str
    temperature: float = 0.2
    description: str = ""


@dataclass
class GatewayConfig:
    version: str = "1.0.0"
    max_retries: int = 3
    backoff_seconds: float = 0.4
    roles: Dict[str, RoleConfig] = field(default_factory=dict)


@dataclass
class InvokeResult:
    content: str
    role_used: str
    model_used: str
    attempts: int
    failovers: int = 0
    raw: Any = None


class GatewayStats:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.retry_count = 0
        self.failover_count = 0
        self.invoke_count = 0
        self.last_role_used: str = ""
        self.last_model_used: str = ""

    def record_invoke(self, role: str, model: str) -> None:
        with self._lock:
            self.invoke_count += 1
            self.last_role_used = role
            self.last_model_used = model

    def record_retry(self) -> None:
        with self._lock:
            self.retry_count += 1

    def record_failover(self) -> None:
        with self._lock:
            self.failover_count += 1

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "invoke_count": self.invoke_count,
                "retry_count": self.retry_count,
                "failover_count": self.failover_count,
                "last_role_used": self.last_role_used,
                "last_model_used": self.last_model_used,
            }

    def reset(self) -> None:
        with self._lock:
            self.retry_count = 0
            self.failover_count = 0
            self.invoke_count = 0
            self.last_role_used = ""
            self.last_model_used = ""


_STATS = GatewayStats()


def gateway_stats() -> GatewayStats:
    return _STATS


def models_yaml_path() -> Path:
    return MODELS_YAML


def _resolve_model_name(configured: str) -> str:
    text = (configured or "").strip()
    if text:
        return text
    return config_mod.settings.openai_model.strip() or "gpt-4o-mini"


def load_gateway_config(path: Optional[Path] = None) -> GatewayConfig:
    yaml_path = path or MODELS_YAML
    data: Dict[str, Any] = {}
    if yaml_path.is_file():
        raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
        if isinstance(raw, dict):
            data = raw

    roles: Dict[str, RoleConfig] = {}
    raw_roles = data.get("roles") or {}
    if isinstance(raw_roles, dict):
        for name, body in raw_roles.items():
            if not isinstance(body, dict):
                body = {}
            roles[str(name)] = RoleConfig(
                name=str(name),
                model=str(body.get("model") or ""),
                temperature=float(body.get("temperature", 0.2)),
                description=str(body.get("description") or ""),
            )

    # Ensure required roles always exist
    for required, temp in (("router", 0.0), ("chat", 0.2), ("fallback", 0.2)):
        if required not in roles:
            roles[required] = RoleConfig(name=required, model="", temperature=temp)

    return GatewayConfig(
        version=str(data.get("version") or "1.0.0"),
        max_retries=max(1, int(data.get("max_retries") or 3)),
        backoff_seconds=float(data.get("backoff_seconds") or 0.4),
        roles=roles,
    )


@lru_cache(maxsize=1)
def _cached_config() -> GatewayConfig:
    return load_gateway_config()


def clear_gateway_cache() -> None:
    _cached_config.cache_clear()
    _build_chat_openai.cache_clear()


def get_gateway_config() -> GatewayConfig:
    return _cached_config()


def list_model_roles() -> List[Dict[str, Any]]:
    cfg = get_gateway_config()
    items = []
    for name, role in cfg.roles.items():
        resolved = _resolve_model_name(role.model)
        items.append(
            {
                "role": name,
                "model": resolved,
                "configured_model": role.model,
                "temperature": role.temperature,
                "description": role.description,
            }
        )
    return items


def is_retryable_error(exc: BaseException) -> bool:
    text = f"{type(exc).__name__}: {exc}".lower()
    return any(m in text for m in _RETRY_MARKERS)


@lru_cache(maxsize=16)
def _build_chat_openai(role: str, model: str, temperature: float) -> ChatOpenAI:
    from app.concurrency import apply_llm_concurrency_limit

    llm = ChatOpenAI(
        model=model,
        api_key=config_mod.settings.openai_api_key,
        base_url=config_mod.settings.openai_base_url,
        temperature=temperature,
    )
    return apply_llm_concurrency_limit(llm)


def get_chat_model(role: str = "chat") -> ChatOpenAI:
    """Return a ChatOpenAI pinned to the role's model ID (from models.yaml + .env)."""
    cfg = get_gateway_config()
    key = (role or "chat").strip() or "chat"
    role_cfg = cfg.roles.get(key) or cfg.roles["chat"]
    model = _resolve_model_name(role_cfg.model)
    return _build_chat_openai(key, model, float(role_cfg.temperature))


def _role_chain(primary_role: str) -> List[str]:
    primary = (primary_role or "chat").strip() or "chat"
    chain = [primary]
    if primary != "fallback":
        chain.append("fallback")
    # de-dupe while preserving order
    seen = set()
    out = []
    for r in chain:
        if r not in seen:
            seen.add(r)
            out.append(r)
    return out


def invoke_with_retry(
    llm: ChatOpenAI,
    messages: Sequence[BaseMessage],
    *,
    max_retries: Optional[int] = None,
    backoff_seconds: Optional[float] = None,
    config: Optional[Dict[str, Any]] = None,
) -> Any:
    """Invoke LLM with retries on transient errors."""
    cfg = get_gateway_config()
    retries = max_retries if max_retries is not None else cfg.max_retries
    backoff = backoff_seconds if backoff_seconds is not None else cfg.backoff_seconds
    last_exc: Optional[BaseException] = None

    for attempt in range(1, retries + 1):
        try:
            return llm.invoke(list(messages), config=config or {})
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if not is_retryable_error(exc) or attempt >= retries:
                raise
            _STATS.record_retry()
            sleep_for = backoff * (2 ** (attempt - 1))
            logger.warning(
                "LLM retry %s/%s after %s (sleep %.2fs)",
                attempt,
                retries,
                exc,
                sleep_for,
            )
            time.sleep(sleep_for)

    assert last_exc is not None
    raise last_exc


def invoke_with_failover(
    messages: Sequence[BaseMessage],
    *,
    role: str = "chat",
    config: Optional[Dict[str, Any]] = None,
    max_retries: Optional[int] = None,
) -> InvokeResult:
    """
    Try primary role (with retries), then fallback role (with retries).
    """
    cfg = get_gateway_config()
    chain = _role_chain(role)
    last_exc: Optional[BaseException] = None
    failovers = 0
    total_attempts = 0

    for idx, role_name in enumerate(chain):
        if idx > 0:
            failovers += 1
            _STATS.record_failover()
            logger.warning("LLM failover -> role=%s", role_name)

        role_cfg = cfg.roles.get(role_name) or cfg.roles["chat"]
        model = _resolve_model_name(role_cfg.model)
        llm = get_chat_model(role_name)
        retries = max_retries if max_retries is not None else cfg.max_retries

        for attempt in range(1, retries + 1):
            total_attempts += 1
            try:
                raw = llm.invoke(list(messages), config=config or {})
                content = raw.content if isinstance(raw.content, str) else str(raw.content)
                _STATS.record_invoke(role_name, model)
                return InvokeResult(
                    content=content.strip(),
                    role_used=role_name,
                    model_used=model,
                    attempts=total_attempts,
                    failovers=failovers,
                    raw=raw,
                )
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                retryable = is_retryable_error(exc)
                if retryable and attempt < retries:
                    _STATS.record_retry()
                    sleep_for = cfg.backoff_seconds * (2 ** (attempt - 1))
                    logger.warning(
                        "LLM role=%s retry %s/%s: %s",
                        role_name,
                        attempt,
                        retries,
                        exc,
                    )
                    time.sleep(sleep_for)
                    continue
                # non-retryable or retries exhausted -> try next role
                logger.warning(
                    "LLM role=%s failed (attempt %s): %s",
                    role_name,
                    attempt,
                    exc,
                )
                break

    if last_exc is not None:
        raise last_exc
    raise RuntimeError("invoke_with_failover: no roles available")


def gateway_health_payload() -> Dict[str, Any]:
    cfg = get_gateway_config()
    roles = {r["role"]: r["model"] for r in list_model_roles()}
    stats = _STATS.snapshot()
    payload = {
        "model_gateway_enabled": True,
        "model_gateway_version": cfg.version,
        "model_roles": roles,
        "model_max_retries": cfg.max_retries,
        "model_retry_count": stats["retry_count"],
        "model_failover_count": stats["failover_count"],
        "model_last_role": stats["last_role_used"],
        "model_last_model": stats["last_model_used"],
    }
    try:
        from app.concurrency import llm_semaphore_health_payload

        payload.update(llm_semaphore_health_payload())
    except Exception:  # noqa: BLE001
        pass
    return payload
