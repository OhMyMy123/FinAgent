"""V4.3 — Tool 执行前 ACL 校验（供各 Tool 模块调用）"""

from __future__ import annotations

from typing import Any, Dict, Optional

from app.user_auth.tool_access import tool_access_denied_response


def require_tool_access(tool_name: str) -> Optional[Dict[str, Any]]:
    denied = tool_access_denied_response(tool_name)
    if denied:
        from app.audit.recorder import record_tool_denied
        from app.user_auth.tool_context import get_current_tool_user

        record_tool_denied(tool_name, get_current_tool_user(), denied)
        return denied
    return None
