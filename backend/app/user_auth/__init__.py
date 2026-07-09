"""V4.2/V4.3 — 用户级 JWT 鉴权 + Tool ACL"""

from app.user_auth.deps import optional_user, require_auth
from app.user_auth.models import CurrentUser
from app.user_auth.scene_access import assert_route_access, assert_scene_access, scene_allowed
from app.user_auth.tool_access import assert_tool_access, list_allowed_tools, tool_acl_enabled, tool_allowed
from app.user_auth.tool_context import clear_current_tool_user, get_current_tool_user, set_current_tool_user
from app.user_auth.users import authenticate_user

__all__ = [
    "CurrentUser",
    "assert_route_access",
    "assert_scene_access",
    "assert_tool_access",
    "authenticate_user",
    "clear_current_tool_user",
    "get_current_tool_user",
    "list_allowed_tools",
    "optional_user",
    "require_auth",
    "scene_allowed",
    "set_current_tool_user",
    "tool_acl_enabled",
    "tool_allowed",
]
