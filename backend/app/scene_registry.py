"""V2.2 — 场景 YAML 插件注册表"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

SCENES_DIR = Path(__file__).resolve().parent.parent / "scenes"


@dataclass
class SceneToolDef:
    name: str
    description: str
    implementation: str


@dataclass
class MockRule:
    tool: str
    args: Dict[str, Any] = field(default_factory=dict)
    when_any: List[str] = field(default_factory=list)
    is_default: bool = False


@dataclass
class SceneDefinition:
    id: str
    name: str
    description: str
    handler: str
    route_keywords: List[str] = field(default_factory=list)
    route_priority: int = 0
    default_fallback: bool = False
    disclaimer: str = ""
    system_prompt: str = ""
    tools: List[SceneToolDef] = field(default_factory=list)
    mock_rules: List[MockRule] = field(default_factory=list)

    @property
    def is_builtin(self) -> bool:
        return self.handler.startswith("builtin:")

    @property
    def is_plugin(self) -> bool:
        return self.handler == "plugin"


_registry: Dict[str, SceneDefinition] = {}


def _parse_tool(raw: dict) -> SceneToolDef:
    return SceneToolDef(
        name=str(raw["name"]),
        description=str(raw.get("description", "")),
        implementation=str(raw.get("implementation", raw["name"])),
    )


def _parse_mock_rule(raw: dict) -> MockRule:
    return MockRule(
        tool=str(raw["tool"]),
        args=dict(raw.get("args") or {}),
        when_any=[str(k) for k in raw.get("when_any", [])],
        is_default=bool(raw.get("default", False)),
    )


def _parse_scene(raw: dict) -> SceneDefinition:
    tools = [_parse_tool(t) for t in raw.get("tools", [])]
    mock_rules = [_parse_mock_rule(r) for r in raw.get("mock_rules", [])]
    return SceneDefinition(
        id=str(raw["id"]),
        name=str(raw.get("name", raw["id"])),
        description=str(raw.get("description", "")),
        handler=str(raw["handler"]),
        route_keywords=[str(k) for k in raw.get("route_keywords", [])],
        route_priority=int(raw.get("route_priority", 0)),
        default_fallback=bool(raw.get("default_fallback", False)),
        disclaimer=str(raw.get("disclaimer", "")),
        system_prompt=str(raw.get("system_prompt", "")).strip(),
        tools=tools,
        mock_rules=mock_rules,
    )


def load_scenes(scenes_dir: Optional[Path] = None, *, force: bool = False) -> Dict[str, SceneDefinition]:
    global _registry
    if _registry and not force:
        return _registry

    directory = scenes_dir or SCENES_DIR
    loaded: Dict[str, SceneDefinition] = {}
    for path in sorted(directory.glob("*.yaml")):
        with open(path, encoding="utf-8") as f:
            raw = yaml.safe_load(f)
        if not raw or "id" not in raw:
            continue
        scene = _parse_scene(raw)
        loaded[scene.id] = scene

    if not loaded:
        raise RuntimeError(f"未在 {directory} 找到任何场景 YAML")

    _registry = loaded
    return _registry


def reload_scenes(scenes_dir: Optional[Path] = None) -> Dict[str, SceneDefinition]:
    return load_scenes(scenes_dir, force=True)


def get_scene(scene_id: str) -> Optional[SceneDefinition]:
    load_scenes()
    return _registry.get(scene_id)


def list_scenes() -> List[SceneDefinition]:
    load_scenes()
    return list(_registry.values())


def list_scene_summaries() -> List[Dict[str, str]]:
    return [
        {
            "id": s.id,
            "name": s.name,
            "description": s.description,
            "handler": s.handler,
        }
        for s in list_scenes()
    ]


def get_default_scene_id() -> str:
    load_scenes()
    for scene in _registry.values():
        if scene.default_fallback:
            return scene.id
    return next(iter(_registry.keys()))


def resolve_scene(message: str, scene: str = "auto") -> str:
    load_scenes()

    if scene != "auto":
        if scene in _registry:
            return scene
        return get_default_scene_id()

    matched: List[SceneDefinition] = []
    for definition in _registry.values():
        if any(kw in message for kw in definition.route_keywords):
            matched.append(definition)

    if matched:
        best = max(matched, key=lambda s: s.route_priority)
        return best.id

    return get_default_scene_id()


def resolve_scene_among(
    message: str,
    allowed_scene_ids: set[str],
    *,
    role_fallback: Optional[str] = None,
) -> str:
    """在允许的场景集合内做关键词路由（用于 JWT 角色 ACL）。"""
    load_scenes()
    if "*" in allowed_scene_ids:
        return resolve_scene(message, "auto")

    matched: List[SceneDefinition] = []
    for definition in _registry.values():
        if definition.id not in allowed_scene_ids:
            continue
        if any(kw in message for kw in definition.route_keywords):
            matched.append(definition)

    if matched:
        return max(matched, key=lambda s: s.route_priority).id

    if role_fallback and role_fallback in allowed_scene_ids and role_fallback in _registry:
        return role_fallback

    for sid in ("teller", "credit_card", "wealth"):
        if sid in allowed_scene_ids and sid in _registry:
            return sid

    for sid in allowed_scene_ids:
        if sid != "auto" and sid in _registry:
            return sid

    return get_default_scene_id()


def match_mock_rule(scene: SceneDefinition, message: str) -> Optional[MockRule]:
    default_rule: Optional[MockRule] = None
    for rule in scene.mock_rules:
        if rule.is_default:
            default_rule = rule
            continue
        if any(kw in message for kw in rule.when_any):
            return rule
    return default_rule
