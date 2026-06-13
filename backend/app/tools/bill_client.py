"""V3.1+ — 通过 HTTP 调用 Java Tool 服务"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict

import app.config as config_mod


class JavaToolError(RuntimeError):
    """Java Tool HTTP 调用失败。"""


def _base_url() -> str:
    return config_mod.settings.java_tool_base_url.rstrip("/")


def _get_json(path: str, params: Dict[str, Any] | None = None, timeout: float = 10.0) -> Dict[str, Any]:
    query = ""
    if params:
        filtered = {k: v for k, v in params.items() if v is not None and v != ""}
        if filtered:
            query = "?" + urllib.parse.urlencode(filtered)
    url = f"{_base_url()}{path}{query}"
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise JavaToolError(f"Java Tool HTTP {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise JavaToolError(f"Java Tool 不可达: {exc.reason}") from exc


def _post_json(path: str, body: Dict[str, Any], timeout: float = 10.0) -> Dict[str, Any]:
    url = f"{_base_url()}{path}"
    payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=payload,
        headers={"Accept": "application/json", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        raise JavaToolError(f"Java Tool HTTP {exc.code}: {raw}") from exc
    except urllib.error.URLError as exc:
        raise JavaToolError(f"Java Tool 不可达: {exc.reason}") from exc


def fetch_bill_summary(month: str) -> Dict[str, Any]:
    return _get_json(f"/api/bills/{urllib.parse.quote(month, safe='')}/summary")


def fetch_list_transactions(
    month: str,
    min_amount: float = 0,
    limit: int = 20,
    merchant_keyword: str = "",
) -> Dict[str, Any]:
    return _get_json(
        f"/api/bills/{urllib.parse.quote(month, safe='')}/transactions",
        {
            "minAmount": min_amount,
            "limit": limit,
            "merchantKeyword": merchant_keyword,
        },
    )


def fetch_card_rules(rule_type: str) -> Dict[str, Any]:
    return _get_json(f"/api/card-rules/{urllib.parse.quote(rule_type, safe='')}")


def fetch_calculate_installment(
    amount: float,
    periods: int,
    annual_fee_rate: float = 0.072,
) -> Dict[str, Any]:
    return _get_json(
        "/api/installments/calculate",
        {"amount": amount, "periods": periods, "annualFeeRate": annual_fee_rate},
    )


def fetch_create_ticket(
    ticket_type: str,
    title: str,
    payload: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    return _post_json(
        "/api/tickets",
        {
            "ticket_type": ticket_type,
            "title": title,
            "payload": payload or {},
        },
    )


def ping_java_tools(timeout: float = 2.0) -> bool:
    try:
        data = _get_json("/api/health", timeout=timeout)
        return data.get("status") == "ok"
    except (JavaToolError, json.JSONDecodeError):
        return False
