"""V3.5 — 多 Agent 工作流 YAML 插件注册表"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

WORKFLOWS_DIR = Path(__file__).resolve().parent.parent.parent / "workflows"

_workflows: Dict[str, "WorkflowDefinition"] = {}
_agent_plugins: Dict[str, "WorkflowAgentPlugin"] = {}


@dataclass
class ToolStepDef:
    tool: str
    args: Dict[str, Any] = field(default_factory=dict)
    save_as: str = ""
    when: str = ""


@dataclass
class MockTemplateDef:
    template: str
    when: str = ""
    is_default: bool = False


@dataclass
class EarlyExitDef:
    when: str
    template: str
    mode: str = "mock"


@dataclass
class WorkflowAgentPlugin:
    id: str
    preprocess: List[str] = field(default_factory=list)
    tools: List[ToolStepDef] = field(default_factory=list)
    postprocess: List[str] = field(default_factory=list)
    early_exit: Optional[EarlyExitDef] = None
    system_prompt: str = ""
    mock_templates: List[MockTemplateDef] = field(default_factory=list)
    is_final: bool = False


@dataclass
class WorkflowDefinition:
    id: str
    name: str
    scene: str
    description: str
    trigger_any: List[str] = field(default_factory=list)
    trigger_all: List[str] = field(default_factory=list)
    trigger_extra_any: List[str] = field(default_factory=list)
    trigger_regex: List[str] = field(default_factory=list)
    route_priority: int = 50
    disclaimer: str = ""
    agents: List[str] = field(default_factory=list)
    agent_overrides: Dict[str, Dict[str, Any]] = field(default_factory=dict)


def _parse_tool_step(raw: dict) -> ToolStepDef:
    return ToolStepDef(
        tool=str(raw["tool"]),
        args=dict(raw.get("args") or {}),
        save_as=str(raw.get("save_as", "")),
        when=str(raw.get("when", "")),
    )


def _parse_mock_template(raw: dict) -> MockTemplateDef:
    return MockTemplateDef(
        template=str(raw.get("template", "")),
        when=str(raw.get("when", "")),
        is_default=bool(raw.get("default", False)),
    )


def _parse_early_exit(raw: dict | None) -> Optional[EarlyExitDef]:
    if not raw:
        return None
    return EarlyExitDef(
        when=str(raw.get("when", "")),
        template=str(raw.get("template", "")),
        mode=str(raw.get("mode", "mock")),
    )


def _parse_agent_plugin(agent_id: str, raw: dict) -> WorkflowAgentPlugin:
    return WorkflowAgentPlugin(
        id=agent_id,
        preprocess=[str(x) for x in raw.get("preprocess") or []],
        tools=[_parse_tool_step(t) for t in raw.get("tools") or []],
        postprocess=[str(x) for x in raw.get("postprocess") or []],
        early_exit=_parse_early_exit(raw.get("early_exit")),
        system_prompt=str(raw.get("system_prompt", "")),
        mock_templates=[_parse_mock_template(t) for t in raw.get("mock_templates") or []],
        is_final=bool(raw.get("is_final", False)),
    )


def _merge_agent_plugin(base: WorkflowAgentPlugin, override: Dict[str, Any]) -> WorkflowAgentPlugin:
    if not override:
        return base
    merged = WorkflowAgentPlugin(
        id=base.id,
        preprocess=list(base.preprocess),
        tools=list(base.tools),
        postprocess=list(base.postprocess),
        early_exit=base.early_exit,
        system_prompt=base.system_prompt,
        mock_templates=list(base.mock_templates),
        is_final=base.is_final,
    )
    if override.get("preprocess"):
        merged.preprocess = [str(x) for x in override["preprocess"]]
    if override.get("postprocess"):
        merged.postprocess = [str(x) for x in override["postprocess"]]
    if override.get("tools"):
        merged.tools = [_parse_tool_step(t) for t in override["tools"]]
    if override.get("early_exit"):
        merged.early_exit = _parse_early_exit(override["early_exit"])
    if override.get("system_prompt"):
        merged.system_prompt = str(override["system_prompt"])
    if override.get("mock_templates"):
        merged.mock_templates = [_parse_mock_template(t) for t in override["mock_templates"]]
    if "is_final" in override:
        merged.is_final = bool(override["is_final"])
    return merged


def load_workflows(force: bool = False) -> Dict[str, WorkflowDefinition]:
    global _workflows, _agent_plugins
    if _workflows and not force:
        return _workflows

    _workflows = {}
    _agent_plugins = {}
    if not WORKFLOWS_DIR.exists():
        return _workflows

    for path in sorted(WORKFLOWS_DIR.glob("*.yaml")):
        with open(path, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

        for agent_id, raw in (data.get("agent_plugins") or {}).items():
            _agent_plugins[str(agent_id)] = _parse_agent_plugin(str(agent_id), raw or {})

        for item in data.get("workflows", []):
            wf = WorkflowDefinition(
                id=str(item["id"]),
                name=str(item.get("name", item["id"])),
                scene=str(item.get("scene", "credit_card")),
                description=str(item.get("description", "")),
                trigger_any=[str(k) for k in item.get("trigger_any") or []],
                trigger_all=[str(k) for k in item.get("trigger_all") or []],
                trigger_extra_any=[str(k) for k in item.get("trigger_extra_any") or []],
                trigger_regex=[str(k) for k in item.get("trigger_regex") or []],
                route_priority=int(item.get("route_priority", 50)),
                disclaimer=str(item.get("disclaimer", "")),
                agents=[str(a) for a in item.get("agents") or []],
                agent_overrides={
                    str(k): dict(v or {}) for k, v in (item.get("agent_overrides") or {}).items()
                },
            )
            _workflows[wf.id] = wf
    return _workflows


def get_agent_plugin(agent_id: str) -> Optional[WorkflowAgentPlugin]:
    load_workflows()
    return _agent_plugins.get(agent_id)


def get_workflow_agent(workflow_id: str, agent_id: str) -> WorkflowAgentPlugin:
    wf = get_workflow(workflow_id)
    if wf is None:
        raise ValueError(f"未知工作流: {workflow_id}")
    base = get_agent_plugin(agent_id)
    if base is None:
        raise ValueError(f"未在 agent_plugins 中注册 Agent: {agent_id}")
    override = wf.agent_overrides.get(agent_id, {})
    return _merge_agent_plugin(base, override)


def list_workflow_summaries() -> List[Dict[str, Any]]:
    return [
        {
            "id": wf.id,
            "name": wf.name,
            "scene": wf.scene,
            "description": wf.description,
            "agents": wf.agents,
            "route_priority": wf.route_priority,
        }
        for wf in load_workflows().values()
    ]


def get_workflow(workflow_id: str) -> Optional[WorkflowDefinition]:
    return load_workflows().get(workflow_id)


def _matches_triggers(message: str, wf: WorkflowDefinition) -> bool:
    text = message.strip()
    if wf.trigger_regex:
        if not any(re.search(pattern, text) for pattern in wf.trigger_regex):
            if not wf.trigger_any or not any(k in text for k in wf.trigger_any):
                return False
    elif wf.trigger_any and not any(k in text for k in wf.trigger_any):
        return False
    if wf.trigger_all and not all(k in text for k in wf.trigger_all):
        return False
    if wf.trigger_extra_any and not any(k in text for k in wf.trigger_extra_any):
        return False
    return bool(wf.trigger_any or wf.trigger_all or wf.trigger_regex)


def resolve_workflow_by_keywords(message: str, scene_id: str) -> Optional[str]:
    """关键词 / 正则匹配工作流（Mock 与 LLM 回退）。"""
    matched: List[WorkflowDefinition] = []

    for wf in load_workflows().values():
        if wf.scene != scene_id:
            continue
        if not _matches_triggers(message, wf):
            continue
        matched.append(wf)

    if not matched:
        return None

    matched.sort(key=lambda w: w.route_priority)
    return matched[0].id
