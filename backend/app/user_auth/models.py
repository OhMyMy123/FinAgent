"""V4.2 — 当前用户模型"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CurrentUser:
    user_id: str
    username: str
    role: str
    auth_method: str = "jwt"
    display_name: str = ""

    def to_public_dict(self) -> dict:
        return {
            "user_id": self.user_id,
            "username": self.username,
            "role": self.role,
            "display_name": self.display_name or self.username,
            "auth_method": self.auth_method,
        }
