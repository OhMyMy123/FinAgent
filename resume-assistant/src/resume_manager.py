from datetime import date
from typing import Any, Dict, List, Optional

import yaml

from src.paths import PLATFORMS_PATH, RESUME_PATH


def load_master():
    # type: () -> Dict[str, Any]
    with open(RESUME_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


def save_master(data):
    # type: (Dict[str, Any]) -> None
    with open(RESUME_PATH, "w", encoding="utf-8") as f:
        yaml.dump(data, f, allow_unicode=True, sort_keys=False)


def bump_version(data: Dict[str, Any], pdf_path: Optional[str] = None) -> Dict[str, Any]:
    parts = str(data.get("version", "1.0.0")).split(".")
    parts[-1] = str(int(parts[-1]) + 1)
    data["version"] = ".".join(parts)
    data["updated_at"] = date.today().isoformat()
    if pdf_path:
        data["pdf_path"] = pdf_path
        data["pdf_updated_at"] = date.today().isoformat()
    return data


def _filter_by_tags(items: List[dict], tag: str) -> List[dict]:
    return [p for p in items if tag in p.get("tags", [])]


def render_text_resume(profile: Optional[str] = None) -> str:
    data = load_master()
    lines = []  # type: List[str]

    basics = data.get("basics", {})
    lines.append(f"【{basics.get('name', '')}】{basics.get('title', '')}")
    lines.append(f"{basics.get('years', '')}年经验 | {basics.get('location', '')}")
    lines.append("")
    lines.append("个人总结")
    lines.append(basics.get("summary", "").strip())
    lines.append("")

    skills = data.get("skills", {})
    if profile and profile in skills:
        lines.append(f"专业技能（{profile}）")
        lines.append("、".join(skills[profile]))
    else:
        lines.append("专业技能")
        for key, items in skills.items():
            lines.append(f"  [{key}] " + "、".join(items))
    lines.append("")

    lines.append("工作经历")
    for exp in data.get("experiences", []):
        lines.append(f"{exp['company']} | {exp['role']} | {exp['period']}")
        for h in exp.get("highlights", []):
            lines.append(f"  · {h}")
    lines.append("")

    projects = data.get("projects", [])
    if profile:
        projects = _filter_by_tags(projects, profile) or projects

    lines.append("项目经历")
    for proj in projects:
        tags = "/".join(proj.get("tags", []))
        lines.append(f"{proj['name']}（{proj['period']}）[{tags}]")
        lines.append(f"  {proj.get('description', '').strip()}")
        lines.append(f"  技术栈：{', '.join(proj.get('tech', []))}")
    lines.append("")

    lines.append("教育经历")
    for edu in data.get("education", []):
        lines.append(f"{edu['school']} | {edu['degree']} | {edu['major']} | {edu['period']}")

    return "\n".join(lines)


def render_platform_resume(platform: str, profile: Optional[str] = None) -> str:
    with open(PLATFORMS_PATH, encoding="utf-8") as f:
        platforms = yaml.safe_load(f)["platforms"]

    if platform not in platforms:
        raise ValueError(f"未知平台: {platform}，可选: {', '.join(platforms)}")

    base = render_text_resume(profile)
    cfg = platforms[platform]
    header = [
        f"=== {cfg['name']} 在线简历草稿 ===",
        f"编辑入口: {cfg.get('resume_edit_url', cfg['web_url'])}",
        f"需填写字段: {', '.join(cfg['fields'])}",
        "",
        cfg.get("notes", "").strip(),
        "",
        "--- 正文（复制到各字段） ---",
        "",
    ]
    return "\n".join(header) + base


def render_sync_checklist() -> str:
    from src.sync_manager import get_pending_sync

    pending = get_pending_sync()
    data = load_master()
    lines = [
        f"主简历版本: {data['version']}（更新于 {data.get('updated_at', '')}）",
        f"PDF 路径: {data.get('pdf_path', '未设置')}",
        f"PDF 更新: {data.get('pdf_updated_at', '未知')}",
        "",
    ]

    if not pending:
        lines.append("[OK] 所有平台已与主简历同步")
        return "\n".join(lines)

    lines.append("待同步平台:")
    for item in pending:
        lines.append(f"  [{item['priority']}] {item['name']}")
        lines.append(f"    当前版本: {item['platform_version']} → 目标: {item['master_version']}")
        if not item.get("attachment_updated"):
            lines.append("    [!] 附件简历需重新上传")
        if item.get("notes"):
            lines.append(f"    备注: {item['notes']}")
        if item.get("edit_url"):
            lines.append(f"    编辑: {item['edit_url']}")
    return "\n".join(lines)
