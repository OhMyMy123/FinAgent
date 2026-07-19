"""V2.3 — 加载 guard_rules.yaml"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

RULES_PATH = Path(__file__).resolve().parent / "guard_rules.yaml"


@dataclass
class SceneGuardRules:
    required_disclaimer: str = ""
    require_tool: Any = False  # str tool name or True
    require_citation_marker: str = ""
    require_grounding: bool = False
    grounding_min_overlap: float = 0.0
    forbidden_reply_phrases: List[str] = field(default_factory=list)


@dataclass
class GuardRules:
    sensitive_input_keywords: List[str] = field(default_factory=list)
    reject_input_keywords: List[str] = field(default_factory=list)
    reject_input_allow_compounds: List[str] = field(default_factory=list)
    handoff_input_keywords: List[str] = field(default_factory=list)
    handoff_message: str = ""
    scenes: Dict[str, SceneGuardRules] = field(default_factory=dict)


_rules: Optional[GuardRules] = None


def _parse_scene_rules(raw: dict) -> SceneGuardRules:
    return SceneGuardRules(
        required_disclaimer=str(raw.get("required_disclaimer", "")),
        require_tool=raw.get("require_tool", False),
        require_citation_marker=str(raw.get("require_citation_marker", "")),
        require_grounding=bool(raw.get("require_grounding", False)),
        grounding_min_overlap=float(raw.get("grounding_min_overlap", 0.0) or 0.0),
        forbidden_reply_phrases=[str(p) for p in raw.get("forbidden_reply_phrases", [])],
    )


def load_guard_rules(*, force: bool = False) -> GuardRules:
    global _rules
    if _rules is not None and not force:
        return _rules

    with open(RULES_PATH, encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    g = raw.get("global", {})
    scenes_raw = raw.get("scenes", {})
    scenes = {sid: _parse_scene_rules(cfg) for sid, cfg in scenes_raw.items()}

    _rules = GuardRules(
        sensitive_input_keywords=[str(k) for k in g.get("sensitive_input_keywords", [])],
        reject_input_keywords=[str(k) for k in g.get("reject_input_keywords", [])],
        reject_input_allow_compounds=[
            str(k) for k in g.get("reject_input_allow_compounds", [])
        ],
        handoff_input_keywords=[str(k) for k in g.get("handoff_input_keywords", [])],
        handoff_message=str(g.get("handoff_message", "")).strip(),
        scenes=scenes,
    )
    return _rules


def get_scene_guard_rules(scene_id: str) -> SceneGuardRules:
    rules = load_guard_rules()
    if scene_id in rules.scenes:
        return rules.scenes[scene_id]
    if scene_id != "plugin" and "plugin" in rules.scenes:
        return rules.scenes["plugin"]
    return SceneGuardRules()
