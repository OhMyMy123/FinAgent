"""V4.2 — FastAPI 鉴权 Depends"""

from __future__ import annotations

from typing import Optional

from fastapi import Header, HTTPException

import app.config as config_mod
from app.user_auth.jwt_tokens import JwtError, decode_access_token, user_from_token_payload
from app.user_auth.models import CurrentUser

ANONYMOUS_USER = CurrentUser(
    user_id="anonymous",
    username="demo",
    role="admin",
    display_name="Demo",
    auth_method="anonymous",
)

SERVICE_USER = CurrentUser(
    user_id="service",
    username="service",
    role="admin",
    display_name="Service API Key",
    auth_method="api_key",
)


def _parse_bearer(authorization: Optional[str]) -> Optional[str]:
    if not authorization or not authorization.startswith("Bearer "):
        return None
    token = authorization[7:].strip()
    return token or None


def resolve_current_user(authorization: Optional[str]) -> CurrentUser:
    settings = config_mod.settings
    token = _parse_bearer(authorization)

    if token and settings.jwt_enabled:
        try:
            payload = decode_access_token(token)
            user = user_from_token_payload(payload)
            if user:
                return user
        except JwtError as exc:
            if settings.api_key_required and token == settings.finagent_api_key.strip():
                return SERVICE_USER
            raise HTTPException(
                status_code=401,
                detail={
                    "code": "invalid_token" if str(exc) != "token_expired" else "token_expired",
                    "message": "JWT 无效或已过期，请重新登录",
                },
            ) from exc

    if token and settings.api_key_required:
        if token == settings.finagent_api_key.strip():
            return SERVICE_USER
        if settings.jwt_enabled:
            raise HTTPException(
                status_code=401,
                detail={"code": "invalid_token", "message": "JWT 或 API Key 无效"},
            )
        raise HTTPException(
            status_code=401,
            detail={"code": "invalid_api_key", "message": "API Key 无效"},
        )

    if settings.jwt_enabled:
        raise HTTPException(
            status_code=401,
            detail={"code": "unauthorized", "message": "请先登录获取 JWT"},
        )

    if settings.api_key_required:
        raise HTTPException(
            status_code=401,
            detail={"code": "unauthorized", "message": "请在 Authorization 头提供 Bearer API Key"},
        )

    return ANONYMOUS_USER


async def require_auth(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
) -> CurrentUser:
    return resolve_current_user(authorization)


async def optional_user(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
) -> Optional[CurrentUser]:
    try:
        user = resolve_current_user(authorization)
    except HTTPException:
        return None
    if user.auth_method == "anonymous":
        return None
    return user
