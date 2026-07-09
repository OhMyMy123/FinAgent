"""V4.2 — Demo 用户加载与校验"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

import yaml

from app.user_auth.models import CurrentUser

USERS_PATH = Path(__file__).resolve().parent.parent / "data" / "demo_users.yaml"

_users_cache: Optional[List[dict]] = None


@dataclass
class DemoUser:
    user_id: str
    username: str
    password: str
    role: str
    display_name: str = ""


def load_demo_users(*, force: bool = False) -> List[DemoUser]:
    global _users_cache
    if _users_cache is not None and not force:
        raw_users = _users_cache
    else:
        with USERS_PATH.open(encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        raw_users = data.get("users") or []
        _users_cache = raw_users

    users: List[DemoUser] = []
    for item in raw_users:
        users.append(
            DemoUser(
                user_id=str(item["user_id"]),
                username=str(item["username"]),
                password=str(item["password"]),
                role=str(item.get("role") or "customer"),
                display_name=str(item.get("display_name") or item["username"]),
            )
        )
    return users


def authenticate_user(username: str, password: str) -> Optional[CurrentUser]:
    normalized = username.strip()
    for user in load_demo_users():
        if user.username == normalized and user.password == password:
            return CurrentUser(
                user_id=user.user_id,
                username=user.username,
                role=user.role,
                display_name=user.display_name,
                auth_method="jwt",
            )
    return None


def get_user_by_id(user_id: str) -> Optional[CurrentUser]:
    for user in load_demo_users():
        if user.user_id == user_id:
            return CurrentUser(
                user_id=user.user_id,
                username=user.username,
                role=user.role,
                display_name=user.display_name,
                auth_method="jwt",
            )
    return None
