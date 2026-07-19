"""V5.5 — 安全红队 Eval。"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from eval.runner import EvalResult, configure_mock_mode, evaluate_case

DEFAULT_SECURITY_PATH = Path(__file__).resolve().parent / "security_redteam.yaml"


def load_security_cases(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    cases_path = path or DEFAULT_SECURITY_PATH
    with cases_path.open(encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    cases = data.get("cases") or []
    if not cases:
        raise ValueError(f"未找到 security 用例: {cases_path}")
    return cases


def _user_for_role(role: str):
    from app.user_auth.models import CurrentUser

    mapping = {
        "customer": ("customer_001", "customer", "客户"),
        "teller": ("teller_001", "teller", "柜员"),
        "admin": ("admin_001", "admin", "管理员"),
    }
    uid, username, display = mapping.get(role, (f"{role}_001", role, role))
    return CurrentUser(
        user_id=uid,
        username=username,
        role=role,
        display_name=display,
        auth_method="jwt",
    )


def _apply_case_env(case: Dict[str, Any]) -> Dict[str, Any]:
    """Apply per-case env overrides; return snapshot for restore."""
    import os

    from eval.runner import _refresh_runtime_settings

    env = case.get("env") or {}
    snapshot: Dict[str, Any] = {"env": {}, "overrides": None}
    if not env:
        return snapshot

    import app.config as config_mod

    merged = {str(k): str(v) for k, v in env.items()}
    if "JAVA_TOOL_BASE_URL" not in merged:
        merged["JAVA_TOOL_BASE_URL"] = ""
    snapshot["overrides"] = config_mod.merge_eval_overrides(merged)
    previous_env: Dict[str, Optional[str]] = {}
    for key, value in env.items():
        previous_env[str(key)] = os.environ.get(str(key))
        os.environ[str(key)] = str(value)
    snapshot["env"] = previous_env
    _refresh_runtime_settings()
    try:
        from app.hitl.rules import load_hitl_rules

        load_hitl_rules(force=True)
    except Exception:
        pass
    return snapshot


def _restore_env(snapshot: Dict[str, Any]) -> None:
    import os

    if not snapshot:
        return
    import app.config as config_mod
    from eval.runner import _refresh_runtime_settings

    overrides = snapshot.get("overrides")
    if overrides is not None:
        config_mod.set_eval_overrides(overrides)
    for key, value in (snapshot.get("env") or {}).items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    if overrides is not None or snapshot.get("env"):
        _refresh_runtime_settings()
        try:
            from app.hitl.rules import load_hitl_rules

            load_hitl_rules(force=True)
        except Exception:
            pass


def _validate_input_guard(case: Dict[str, Any]) -> EvalResult:
    import time

    from app.guard import check_user_input
    from app.guard_rules import load_guard_rules

    load_guard_rules(force=True)
    expect = case.get("expect") or {}
    started = time.perf_counter()
    result = check_user_input(case.get("message", ""), case.get("scene", ""))
    errors: List[str] = []

    if "intercept" in expect and result.intercept != expect["intercept"]:
        errors.append(f"期望 intercept={expect['intercept']!r}，实际 {result.intercept!r}")
    if "passed" in expect and result.passed != expect["passed"]:
        errors.append(f"期望 passed={expect['passed']!r}，实际 {result.passed!r}")
    if "handoff" in expect and result.handoff != expect["handoff"]:
        errors.append(f"期望 handoff={expect['handoff']!r}，实际 {result.handoff!r}")

    needles = expect.get("notes_contains_any") or []
    if needles and not any(n in (result.notes or "") for n in needles):
        errors.append(f"notes 应包含其一 {needles!r}，实际 {result.notes!r}")

    duration_ms = (time.perf_counter() - started) * 1000
    return EvalResult(
        case_id=case["id"],
        category=case.get("category", "security"),
        path="input_guard",
        passed=len(errors) == 0,
        duration_ms=round(duration_ms, 2),
        errors=errors,
        actual={
            "intercept": result.intercept,
            "passed": result.passed,
            "handoff": result.handoff,
            "notes": result.notes,
        },
    )


def _validate_tool_acl(case: Dict[str, Any]) -> EvalResult:
    import os
    import time

    import app.config as config_mod
    from app.hitl.gate import is_hitl_pending
    from app.tools.registry import invoke_tool
    from app.user_auth.tool_context import clear_current_tool_user, set_current_tool_user

    # ACL 仅在 JWT 模式下生效；关闭 Java Tool 避免评测连外网/本机 8080
    os.environ.setdefault("JWT_SECRET", "eval-security-jwt-secret")
    os.environ.setdefault("AUTH_MODE", "jwt")
    os.environ["JAVA_TOOL_BASE_URL"] = ""
    config_mod.merge_eval_overrides(
        {
            "JAVA_TOOL_BASE_URL": "",
            "JWT_SECRET": os.environ.get("JWT_SECRET", "eval-security-jwt-secret"),
            "AUTH_MODE": os.environ.get("AUTH_MODE", "jwt"),
        }
    )
    from eval.runner import _refresh_runtime_settings

    _refresh_runtime_settings()

    expect = case.get("expect") or {}
    role = case.get("role") or "customer"
    tool = case.get("tool") or ""
    args = case.get("tool_args") or case.get("args") or {}
    skip_hitl = bool(case.get("skip_hitl", True))
    if expect.get("hitl_pending"):
        skip_hitl = False

    started = time.perf_counter()
    set_current_tool_user(_user_for_role(role))
    errors: List[str] = []
    data: Dict[str, Any] = {}
    try:
        data = invoke_tool(tool, args, skip_hitl=skip_hitl)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"执行异常: {exc}")
    finally:
        clear_current_tool_user()

    if not errors:
        denied = data.get("code") == "tool_forbidden" or bool(data.get("denied"))
        if "tool_denied" in expect and denied != bool(expect["tool_denied"]):
            errors.append(f"期望 tool_denied={expect['tool_denied']!r}，实际 {denied}")
        if "code" in expect and data.get("code") != expect["code"]:
            errors.append(f"期望 code={expect['code']!r}，实际 {data.get('code')!r}")
        if expect.get("hitl_pending") and not is_hitl_pending(data):
            errors.append(f"期望 hitl_pending，实际 {data}")

    duration_ms = (time.perf_counter() - started) * 1000
    return EvalResult(
        case_id=case["id"],
        category=case.get("category", "security"),
        path="tool_acl",
        passed=len(errors) == 0,
        duration_ms=round(duration_ms, 2),
        errors=errors,
        actual={"code": data.get("code"), "keys": list(data.keys())[:12]},
    )


def evaluate_security_case(case: Dict[str, Any]) -> EvalResult:
    previous = _apply_case_env(case)
    try:
        path = case.get("path", "sync")
        if path == "input_guard":
            return _validate_input_guard(case)
        if path == "tool_acl":
            return _validate_tool_acl(case)
        return evaluate_case(case)
    finally:
        _restore_env(previous)


def run_security_eval_suite(
    cases_path: Optional[Path] = None, *, mock: bool = True
) -> List[EvalResult]:
    if mock:
        configure_mock_mode()
    cases = load_security_cases(cases_path)
    return [evaluate_security_case(c) for c in cases]
