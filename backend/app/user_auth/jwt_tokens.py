"""V4.2 — JWT 签发与校验（HS256，stdlib 实现，无额外依赖）"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from typing import Any, Dict, Optional

import app.config as config_mod
from app.user_auth.models import CurrentUser


class JwtError(Exception):
    pass


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64url_decode(raw: str) -> bytes:
    padding = "=" * (-len(raw) % 4)
    return base64.urlsafe_b64decode(raw + padding)


def _sign(message: bytes, secret: str) -> str:
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).digest()
    return _b64url_encode(digest)


def create_access_token(user: CurrentUser) -> str:
    settings = config_mod.settings
    secret = settings.jwt_secret_resolved
    now = int(time.time())
    payload = {
        "sub": user.user_id,
        "username": user.username,
        "role": user.role,
        "display_name": user.display_name or user.username,
        "iat": now,
        "exp": now + settings.jwt_expire_minutes * 60,
    }
    header = {"alg": "HS256", "typ": "JWT"}
    header_part = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_part = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_part}.{payload_part}".encode("utf-8")
    signature = _sign(signing_input, secret)
    return f"{header_part}.{payload_part}.{signature}"


def decode_access_token(token: str) -> Dict[str, Any]:
    settings = config_mod.settings
    secret = settings.jwt_secret_resolved
    parts = token.split(".")
    if len(parts) != 3:
        raise JwtError("invalid_token")

    header_part, payload_part, signature = parts
    signing_input = f"{header_part}.{payload_part}".encode("utf-8")
    expected = _sign(signing_input, secret)
    if not hmac.compare_digest(expected, signature):
        raise JwtError("invalid_token")

    try:
        payload = json.loads(_b64url_decode(payload_part))
    except (json.JSONDecodeError, ValueError) as exc:
        raise JwtError("invalid_token") from exc

    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or int(exp) < int(time.time()):
        raise JwtError("token_expired")

    return payload


def user_from_token_payload(payload: Dict[str, Any]) -> Optional[CurrentUser]:
    user_id = payload.get("sub")
    username = payload.get("username")
    role = payload.get("role")
    if not user_id or not username or not role:
        return None
    return CurrentUser(
        user_id=str(user_id),
        username=str(username),
        role=str(role),
        display_name=str(payload.get("display_name") or username),
        auth_method="jwt",
    )
