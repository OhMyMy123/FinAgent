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

# auto 误路由到无权场景时，可回落到角色「主场景」（仅这些角色）
ROLE_HOME_SCENE: dict[str, str] = {
    "teller": "teller",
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
    """返回实际应使用的场景 id（auto 会解析并做角色纠偏）。

    - customer 问理财仍 403（无权 wealth）
    - teller 问监管/理财办法：纠偏到 teller，避免落到 credit_card/wealth
    """
    from app.scene_registry import resolve_scene, resolve_scene_among

    assert_scene_access(user, requested_scene, message)

    if requested_scene != "auto":
        return requested_scene

    resolved = resolve_scene(message, "auto")
    if scene_allowed(user, resolved):
        return resolved

    home = ROLE_HOME_SCENE.get(user.role)
    allowed = allowed_scenes(user.role)
    if home and home in allowed:
        # 柜员等角色：在允许集合内重路由，默认回主场景
        return resolve_scene_among(message, allowed, role_fallback=home)

    # 其他角色保持严格拒绝（如 customer → wealth）
    assert_scene_access(user, resolved, message)
    return resolved
