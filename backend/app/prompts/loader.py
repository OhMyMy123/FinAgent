"""V5.1 — Prompt 配置加载（YAML + 版本）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

# backend/prompts/
PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"


class PromptNotFoundError(KeyError):
    """指定 prompt id / 版本不存在。"""


@dataclass(frozen=True)
class PromptRecord:
    id: str
    version: str
    template: str
    description: str = ""
    kind: str = "system"
    meta: Dict[str, Any] = field(default_factory=dict)
    source_path: str = ""

    def render(self, **kwargs: Any) -> str:
        """仅替换 {identifier} 占位符，避免 JSON 花括号被 format 解析。"""
        import re

        values: Dict[str, Any] = {}
        values.update(self.meta.get("defaults") or {})
        values.update(kwargs)

        def _repl(match: re.Match[str]) -> str:
            key = match.group(1)
            if key in values:
                return str(values[key])
            return match.group(0)

        return re.sub(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}", _repl, self.template).strip()


def prompts_dir() -> Path:
    return PROMPTS_DIR


def _read_yaml(path: Path) -> Dict[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"Prompt 文件必须是 mapping: {path}")
    return raw


def _parse_simple_file(path: Path, data: Dict[str, Any]) -> PromptRecord:
    pid = str(data.get("id") or path.stem).strip()
    template = str(data.get("template") or data.get("system") or "").strip()
    if not template:
        raise ValueError(f"Prompt 缺少 template: {path}")
    defaults = dict(data.get("defaults") or {})
    # 顶层常见字段并入 defaults，便于 {disclaimer} 等
    for key in ("disclaimer", "default_month"):
        if key in data and key not in defaults:
            defaults[key] = data[key]
    return PromptRecord(
        id=pid,
        version=str(data.get("version") or "0.0.0"),
        template=template,
        description=str(data.get("description") or "").strip(),
        kind=str(data.get("kind") or "system"),
        meta={"defaults": defaults, **{k: v for k, v in data.items() if k not in (
            "id", "version", "template", "system", "description", "kind", "defaults", "agents", "prompts"
        )}},
        source_path=str(path),
    )


def _index_all() -> Dict[str, PromptRecord]:
    """扫描 prompts 目录，建立 id → PromptRecord。子 prompt 用 dotted id。"""
    out: Dict[str, PromptRecord] = {}
    if not PROMPTS_DIR.is_dir():
        return out

    for path in sorted(PROMPTS_DIR.glob("*.yaml")):
        data = _read_yaml(path)
        agents = data.get("agents") or data.get("prompts")
        if isinstance(agents, dict):
            catalog_id = str(data.get("id") or path.stem).strip()
            catalog_ver = str(data.get("version") or "0.0.0")
            catalog_desc = str(data.get("description") or "").strip()
            shared_defaults = dict(data.get("defaults") or {})
            if "disclaimer" in data:
                shared_defaults.setdefault("disclaimer", data["disclaimer"])
            # 目录本身也可被列出（无 template 时仅作 catalog）
            for agent_id, body in agents.items():
                if not isinstance(body, dict):
                    continue
                template = str(body.get("template") or body.get("system") or "").strip()
                if not template:
                    continue
                defaults = dict(shared_defaults)
                defaults.update(body.get("defaults") or {})
                for key in ("disclaimer",):
                    if key in body:
                        defaults[key] = body[key]
                dotted = f"{catalog_id}.{agent_id}"
                out[dotted] = PromptRecord(
                    id=dotted,
                    version=str(body.get("version") or catalog_ver),
                    template=template,
                    description=str(body.get("description") or catalog_desc).strip(),
                    kind=str(body.get("kind") or "workflow_agent"),
                    meta={"defaults": defaults, "catalog_id": catalog_id, "agent_id": agent_id},
                    source_path=str(path),
                )
            continue

        record = _parse_simple_file(path, data)
        out[record.id] = record
    return out


@lru_cache(maxsize=1)
def _cached_index() -> Dict[str, PromptRecord]:
    return _index_all()


def clear_prompt_cache() -> None:
    _cached_index.cache_clear()


def list_prompt_catalog() -> List[Dict[str, Any]]:
    items = []
    for pid, rec in sorted(_cached_index().items()):
        items.append(
            {
                "id": rec.id,
                "version": rec.version,
                "kind": rec.kind,
                "description": rec.description,
                "source_path": rec.source_path,
            }
        )
    return items


def load_prompt(name: str, version: Optional[str] = None) -> PromptRecord:
    """按 id 加载 Prompt；优先 Langfuse（可选），失败回退本地 YAML。version 给定时必须匹配。"""
    key = (name or "").strip()
    if not key:
        raise PromptNotFoundError("prompt name 为空")

    # V5.4 — Langfuse Prompt（可选）；指定 version 时仅在数值可解析时尝试远程
    try:
        from app.observability import fetch_langfuse_prompt_text

        lf_version: Optional[int] = None
        if version is not None:
            try:
                lf_version = int(str(version).split(".")[0]) if "." not in str(version) else None
            except ValueError:
                lf_version = None
            # 带语义版本号时跳过远程精确匹配，直接走本地
            if lf_version is None and version is not None:
                pass
            else:
                remote = fetch_langfuse_prompt_text(key, version=lf_version)
                if remote:
                    return PromptRecord(
                        id=key,
                        version=str(remote["version"]),
                        template=str(remote["template"]),
                        description="Langfuse remote prompt",
                        kind="system",
                        meta={"source": "langfuse"},
                        source_path="langfuse",
                    )
        else:
            remote = fetch_langfuse_prompt_text(key)
            if remote:
                return PromptRecord(
                    id=key,
                    version=str(remote["version"]),
                    template=str(remote["template"]),
                    description="Langfuse remote prompt",
                    kind="system",
                    meta={"source": "langfuse"},
                    source_path="langfuse",
                )
    except Exception:
        pass

    index = _cached_index()
    rec = index.get(key)
    if rec is None:
        raise PromptNotFoundError(f"未找到 prompt: {key}")
    if version is not None and str(version) != rec.version:
        raise PromptNotFoundError(
            f"prompt {key} 版本不匹配：需要 {version}，实际 {rec.version}"
        )
    return rec


def render_prompt(name: str, version: Optional[str] = None, **kwargs: Any) -> str:
    """加载并渲染。"""
    return load_prompt(name, version=version).render(**kwargs)


def get_workflow_agent_prompt(agent_id: str, **kwargs: Any) -> str:
    """工作流子 Agent Prompt；缺失时返回安全默认文案。"""
    dotted = f"workflow_agents.{agent_id}"
    try:
        return render_prompt(dotted, **kwargs)
    except PromptNotFoundError:
        return (
            f"你是 FinAgent 工作流 Agent（{agent_id}）。"
            "基于数据回答，禁止编造数值。"
        )
