"""V4.3 — Tool 级权限隔离（Tool ACL）"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Optional, Set

import yaml

import app.config as config_mod
from app.user_auth.models import CurrentUser
from app.user_auth.tool_context import get_current_tool_user

ACL_PATH = Path(__file__).resolve().parent.parent / "data" / "tool_acl.yaml"


@lru_cache(maxsize=1)
def _load_role_tools() -> Dict[str, Set[str]]:
    with ACL_PATH.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    roles = data.get("roles") or {}
    parsed: Dict[str, Set[str]] = {}
    for role, cfg in roles.items():
        allow = cfg.get("allow") or []
        parsed[str(role)] = {str(item) for item in allow}
    return parsed


def reload_tool_acl() -> None:
    _load_role_tools.cache_clear()


def allowed_tools(role: str) -> Set[str]:
    return _load_role_tools().get(role, set())


def tool_acl_enabled() -> bool:
    if not config_mod.settings.jwt_enabled:
        return False
    user = get_current_tool_user()
    if user is None:
        return False
    return user.auth_method != "anonymous"


def tool_allowed(user: CurrentUser, tool_name: str) -> bool:
    if not config_mod.settings.jwt_enabled and user.auth_method == "anonymous":
        return True
    tools = allowed_tools(user.role)
    if "*" in tools:
        return True
    return tool_name in tools


def list_allowed_tools(user: CurrentUser) -> list[str]:
    tools = allowed_tools(user.role)
    if "*" in tools:
        from app.tools.registry import TOOL_REGISTRY

        return sorted(TOOL_REGISTRY.keys())
    return sorted(tools)


def tool_access_denied_response(tool_name: str, user: Optional[CurrentUser] = None) -> Optional[Dict[str, Any]]:
    """Tool 入口统一校验；无权限时返回结构化 error，否则 None。"""
    if not tool_acl_enabled():
        return None
    current = user or get_current_tool_user()
    if current is None:
        return None
    if tool_allowed(current, tool_name):
        return None
    return {
        "error": f"角色 {current.role!r} 无权调用 Tool {tool_name!r}",
        "code": "tool_forbidden",
        "tool": tool_name,
    }


def assert_tool_access(user: CurrentUser, tool_name: str) -> None:
    if tool_allowed(user, tool_name):
        return
    from fastapi import HTTPException

    raise HTTPException(
        status_code=403,
        detail={
            "code": "tool_forbidden",
            "message": f"角色 {user.role!r} 无权调用 Tool {tool_name!r}",
            "tool": tool_name,
        },
    )
