"""V4.5 — 加载 hitl_rules.yaml"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

RULES_PATH = Path(__file__).resolve().parent.parent / "data" / "hitl_rules.yaml"


@dataclass
class HandoffRules:
    auto_ticket: bool = True
    ticket_type: str = "handoff"
    title_template: str = "用户转人工：{preview}"


@dataclass
class HitlRules:
    enabled: bool = True
    confirm_tools: List[str] = field(default_factory=list)
    confirm_with_threshold: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    confirm_prompt: str = ""
    handoff: HandoffRules = field(default_factory=HandoffRules)


_rules: Optional[HitlRules] = None


def load_hitl_rules(*, force: bool = False) -> HitlRules:
    global _rules
    if _rules is not None and not force:
        return _rules

    with open(RULES_PATH, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    handoff_raw = raw.get("handoff") or {}
    messages = raw.get("messages") or {}
    _rules = HitlRules(
        enabled=bool(raw.get("enabled", True)),
        confirm_tools=[str(t) for t in raw.get("confirm_tools", [])],
        confirm_with_threshold={
            str(k): dict(v) for k, v in (raw.get("confirm_with_threshold") or {}).items()
        },
        confirm_prompt=str(messages.get("confirm_prompt", "")).strip(),
        handoff=HandoffRules(
            auto_ticket=bool(handoff_raw.get("auto_ticket", True)),
            ticket_type=str(handoff_raw.get("ticket_type", "handoff")),
            title_template=str(
                handoff_raw.get("title_template", "用户转人工：{preview}")
            ),
        ),
    )
    return _rules


def hitl_enabled() -> bool:
    import app.config as config_mod

    flag = getattr(config_mod.settings, "hitl_enabled", True)
    return bool(flag) and load_hitl_rules().enabled
