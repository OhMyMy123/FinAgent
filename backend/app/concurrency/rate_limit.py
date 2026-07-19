"""V5.7 — 简易滑动窗口 API 限流。"""

from __future__ import annotations

import hashlib
import threading
import time
from collections import defaultdict, deque
from typing import Deque, Dict, Optional, Tuple

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

import app.config as config_mod

_PROTECTED_PREFIXES = (
    "/api/chat",
)

_lock = threading.Lock()
_windows: Dict[str, Deque[float]] = defaultdict(deque)
_reject_count = 0
_allow_count = 0


def reset_rate_limiter() -> None:
    global _reject_count, _allow_count
    with _lock:
        _windows.clear()
        _reject_count = 0
        _allow_count = 0


def rate_limit_stats() -> Dict[str, object]:
    with _lock:
        return {
            "enabled": bool(config_mod.settings.rate_limit_enabled),
            "max_requests": int(config_mod.settings.rate_limit_max_requests),
            "window_seconds": int(config_mod.settings.rate_limit_window_seconds),
            "allow_count": _allow_count,
            "reject_count": _reject_count,
            "tracked_keys": len(_windows),
        }


def rate_limit_health_payload() -> Dict[str, object]:
    snap = rate_limit_stats()
    return {
        "rate_limit_enabled": bool(snap["enabled"]),
        "rate_limit_max_requests": int(snap["max_requests"]),  # type: ignore[arg-type]
        "rate_limit_window_seconds": int(snap["window_seconds"]),  # type: ignore[arg-type]
        "rate_limit_allow_count": int(snap["allow_count"]),  # type: ignore[arg-type]
        "rate_limit_reject_count": int(snap["reject_count"]),  # type: ignore[arg-type]
    }


def _client_key(request: Request) -> str:
    auth = (request.headers.get("authorization") or "").strip()
    if auth:
        digest = hashlib.sha256(auth.encode("utf-8")).hexdigest()[:24]
        return f"auth:{digest}"
    host = request.client.host if request.client else "unknown"
    return f"ip:{host}"


def _is_protected(path: str) -> bool:
    for prefix in _PROTECTED_PREFIXES:
        if path == prefix or path.startswith(prefix + "/"):
            return True
    return False


def check_rate_limit(key: str, *, now: Optional[float] = None) -> Tuple[bool, int]:
    """
    返回 (allowed, retry_after_seconds)。
    关闭限流时始终允许。
    """
    global _allow_count, _reject_count

    if not config_mod.settings.rate_limit_enabled:
        return True, 0

    max_req = max(1, int(config_mod.settings.rate_limit_max_requests))
    window = max(1, int(config_mod.settings.rate_limit_window_seconds))
    ts = time.time() if now is None else float(now)

    with _lock:
        q = _windows[key]
        cutoff = ts - window
        while q and q[0] < cutoff:
            q.popleft()
        if len(q) >= max_req:
            _reject_count += 1
            oldest = q[0] if q else ts
            retry_after = max(1, int(window - (ts - oldest)) + 1)
            return False, retry_after
        q.append(ts)
        _allow_count += 1
        return True, 0


class RateLimitMiddleware(BaseHTTPMiddleware):
    """对 /api/chat* 做滑动窗口限流；超限 429。"""

    async def dispatch(self, request: Request, call_next) -> Response:
        path = request.url.path
        if request.method.upper() == "OPTIONS" or not _is_protected(path):
            return await call_next(request)

        key = _client_key(request)
        allowed, retry_after = check_rate_limit(key)
        if not allowed:
            return JSONResponse(
                status_code=429,
                content={
                    "code": "rate_limited",
                    "message": (
                        f"请求过于频繁，请 {retry_after} 秒后重试"
                        f"（窗口 {config_mod.settings.rate_limit_window_seconds}s / "
                        f"{config_mod.settings.rate_limit_max_requests} 次）"
                    ),
                    "retry_after": retry_after,
                },
                headers={"Retry-After": str(retry_after)},
            )
        return await call_next(request)
