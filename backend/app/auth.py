"""V2.5/V4.2 — 平台鉴权（API Key 兼容层）"""

from typing import Optional

from fastapi import Header, HTTPException

import app.config as config_mod


async def require_api_key(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
) -> None:
    """V2.5 服务级 API Key；V4.2 新路由请使用 user_auth.require_auth。"""
    expected = config_mod.settings.finagent_api_key.strip()
    if not expected:
        return

    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=401,
            detail={"code": "unauthorized", "message": "请在 Authorization 头提供 Bearer API Key"},
        )

    token = authorization[7:].strip()
    if token != expected:
        raise HTTPException(
            status_code=401,
            detail={"code": "invalid_api_key", "message": "API Key 无效"},
        )
