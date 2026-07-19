"""V5.0+ — Admin 读写 backend/.env 并热加载 Settings。"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import app.config as config_mod
from app.settings_catalog import SETTING_FIELDS, fields_by_key, render_env_file

logger = logging.getLogger(__name__)


def _current_env_map() -> Dict[str, str]:
    """合并 catalog 默认值、文件值、当前 Settings 相关键。"""
    path = config_mod.env_file_path()
    file_vals: Dict[str, Optional[str]] = {}
    if config_mod.dotenv_values is not None and path.is_file():
        file_vals = dict(config_mod.dotenv_values(path) or {})

    out: Dict[str, str] = {}
    for field in SETTING_FIELDS:
        if field.key in file_vals and file_vals[field.key] is not None:
            out[field.key] = str(file_vals[field.key]).strip()
        else:
            out[field.key] = field.default
    return out


def list_settings_for_admin() -> Dict[str, Any]:
    values = _current_env_map()
    items: List[Dict[str, Any]] = []
    for field in SETTING_FIELDS:
        items.append(
            {
                "key": field.key,
                "label": field.label,
                "group": field.group,
                "description": field.description,
                "kind": field.kind,
                "choices": field.choices,
                "default": field.default,
                "value": values.get(field.key, field.default),
            }
        )
    return {
        "env_path": str(config_mod.env_file_path()),
        "items": items,
        "note": "保存后写入 backend/.env 并热加载；JWT/端口类建议重启后端进程。",
    }


def _validate_updates(updates: Dict[str, str]) -> None:
    meta = fields_by_key()
    for key, value in updates.items():
        if key not in meta:
            raise ValueError(f"未知配置项: {key}")
        field = meta[key]
        text = str(value).strip()
        if field.kind == "bool":
            if text.lower() not in ("true", "false", "1", "0", "yes", "no", ""):
                raise ValueError(f"{key} 应为 true/false")
        if field.kind == "choice" and field.choices:
            if text and text not in field.choices:
                raise ValueError(f"{key} 必须是 {field.choices} 之一")
        if field.kind == "number" and text:
            float(text)  # may raise


def normalize_bool_str(value: str) -> str:
    v = value.strip().lower()
    if v in ("1", "true", "yes"):
        return "true"
    if v in ("0", "false", "no", ""):
        return "false"
    return value.strip()


def apply_settings_updates(updates: Dict[str, str]) -> Dict[str, Any]:
    _validate_updates(updates)
    current = _current_env_map()
    meta = fields_by_key()
    for key, value in updates.items():
        field = meta[key]
        text = str(value).strip()
        if field.kind == "bool":
            text = normalize_bool_str(text)
        current[key] = text

    path = config_mod.env_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    content = render_env_file(current)
    path.write_text(content, encoding="utf-8")
    reload_runtime_settings()
    return list_settings_for_admin()


def reload_runtime_settings() -> None:
    """重新加载 .env → Settings，并刷新持有 settings 引用的模块。"""
    path = config_mod.env_file_path()
    if config_mod.dotenv_values is not None and path.is_file():
        config_mod._FILE_VALUES = dict(config_mod.dotenv_values(path) or {})
    if config_mod.load_dotenv is not None and path.is_file():
        config_mod.load_dotenv(path, override=True)

    new_settings = config_mod.Settings()
    config_mod.settings = new_settings

    # 同步 `from app.config import settings` 的模块引用
    try:
        import app.agents.credit_card as cc
        import app.agents.plugin as plugin
        import app.agents.teller as teller
        import app.checkpoint as checkpoint
        import app.orchestrator as orch
        import app.tracing as tracing
        from app.observability import reset_langfuse_client

        cc.settings = new_settings
        plugin.settings = new_settings
        teller.settings = new_settings
        checkpoint.settings = new_settings
        orch.settings = new_settings
        tracing.settings = new_settings
        reset_langfuse_client()
        if hasattr(tracing, "_reset_handler_cache"):
            tracing._reset_handler_cache()
    except Exception as exc:  # noqa: BLE001
        logger.warning("patch settings refs: %s", exc)

    try:
        from app.rag.retriever import clear_rag_cache

        clear_rag_cache()
    except Exception:  # noqa: BLE001
        pass

    try:
        from app.workflows.llm_router import clear_workflow_router_llm_cache
        from app.workflows.workflow_llm import clear_workflow_llm_cache

        clear_workflow_llm_cache()
        clear_workflow_router_llm_cache()
    except Exception:  # noqa: BLE001
        pass

    try:
        import app.agents.credit_card as cc
        import app.agents.plugin as plugin
        import app.agents.teller as teller

        if hasattr(cc, "_get_llm_agent"):
            cc._get_llm_agent.cache_clear()
        if hasattr(teller, "_get_llm_agent"):
            teller._get_llm_agent.cache_clear()
    except Exception:  # noqa: BLE001
        pass

    try:
        from app.prompts import clear_prompt_cache

        clear_prompt_cache()
    except Exception:  # noqa: BLE001
        pass

    try:
        from app.model_gateway import clear_gateway_cache

        clear_gateway_cache()
    except Exception:  # noqa: BLE001
        pass

    logger.info("Settings reloaded from %s", path)
