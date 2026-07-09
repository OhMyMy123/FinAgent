"""V4.2 — 场景级粗粒度访问控制（V4.3 Tool ACL 见 tool_access.py）"""

from __future__ import annotations

from typing import Set

import app.config as config_mod
from app.user_auth.models import CurrentUser

ROLE_SCENES: dict[str, Set[str]] = {
    "customer": {"credit_card", "auto"},
    "teller": {"teller", "auto"},
    "wealth_advisor": {"wealth", "auto"},
    "admin": {"*"},
}


def allowed_scenes(role: str) -> Set[str]:
    return ROLE_SCENES.get(role, set())


def scene_allowed(user: CurrentUser, scene_id: str) -> bool:
    if not config_mod.settings.jwt_enabled and user.auth_method == "anonymous":
        return True
    scenes = allowed_scenes(user.role)
    if "*" in scenes:
        return True
    return scene_id in scenes


def assert_scene_access(user: CurrentUser, scene_id: str, message: str = "") -> None:
    if scene_allowed(user, scene_id):
        return
    from app.audit.recorder import record_acl_scene_denied
    from fastapi import HTTPException

    record_acl_scene_denied(user, scene_id, message)
    raise HTTPException(
        status_code=403,
        detail={
            "code": "scene_forbidden",
            "message": f"角色 {user.role!r} 无权访问场景 {scene_id!r}",
        },
    )


def assert_route_access(user: CurrentUser, message: str, requested_scene: str) -> str:
    """校验请求场景与智能路由解析后的场景均在该角色 ACL 内。"""
    from app.scene_registry import resolve_scene

    assert_scene_access(user, requested_scene, message)
    resolved = resolve_scene(message, requested_scene)
    if resolved != requested_scene:
        assert_scene_access(user, resolved, message)
    return resolved
