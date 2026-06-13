import json
import uuid
from datetime import date
from typing import Any, Dict, List, Optional

from src.paths import APPLICATIONS_PATH


def _load():
    # type: () -> Dict[str, Any]
    with open(APPLICATIONS_PATH, encoding="utf-8") as f:
        return json.load(f)


def _save(data):
    # type: (Dict[str, Any]) -> None
    with open(APPLICATIONS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def add_application(
    company: str,
    title: str,
    platform: str,
    profile: str,
    score: int = 0,
    status: str = "待投递",
    notes: str = "",
    jd_snippet: str = "",
) -> str:
    data = _load()
    app_id = str(uuid.uuid4())[:8]
    entry = {
        "id": app_id,
        "company": company,
        "title": title,
        "platform": platform,
        "profile": profile,
        "score": score,
        "status": status,
        "notes": notes,
        "jd_snippet": jd_snippet[:500],
        "created_at": date.today().isoformat(),
        "updated_at": date.today().isoformat(),
    }
    data["applications"].append(entry)
    _save(data)
    return app_id


def update_status(app_id: str, status: str, notes: str = "") -> str:
    data = _load()
    for app in data["applications"]:
        if app["id"] == app_id:
            app["status"] = status
            app["updated_at"] = date.today().isoformat()
            if notes:
                app["notes"] = notes
            _save(data)
            return f"已更新 {app_id} → {status}"
    raise ValueError(f"未找到申请记录: {app_id}")


def list_applications(status=None):
    # type: (Optional[str]) -> List[Dict[str, Any]]
    apps = _load()["applications"]
    if status:
        apps = [a for a in apps if a["status"] == status]
    return sorted(apps, key=lambda a: a.get("created_at", ""), reverse=True)


def format_applications(status=None):
    # type: (Optional[str]) -> str
    apps = list_applications(status)
    if not apps:
        return "暂无投递记录"

    lines = []
    for a in apps:
        lines.append(
            f"[{a['id']}] {a['status']} | {a['platform']} | {a['company']} - {a['title']}"
        )
        lines.append(f"    方向: {a['profile']} | 匹配分: {a['score']} | {a['created_at']}")
        if a.get("notes"):
            lines.append(f"    备注: {a['notes']}")
    return "\n".join(lines)
