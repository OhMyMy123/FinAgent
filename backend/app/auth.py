"""V2.5 — 可选 Bearer API Key 鉴权（未配置 FINAGENT_API_KEY 则 Demo 模式放行）"""

from typing import Optional

from fastapi import Header, HTTPException

import app.config as config_mod


async def require_api_key(
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
) -> None:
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
