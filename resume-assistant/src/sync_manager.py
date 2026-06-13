import json
from datetime import date
from typing import Any, Dict, List

import yaml

from src.paths import PLATFORMS_PATH, RESUME_PATH, SYNC_STATE_PATH


def _load_sync_state():
    # type: () -> Dict[str, Any]
    with open(SYNC_STATE_PATH, encoding="utf-8") as f:
        return json.load(f)


def _save_sync_state(state):
    # type: (Dict[str, Any]) -> None
    with open(SYNC_STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def _load_master_version() -> str:
    import yaml as y

    with open(RESUME_PATH, encoding="utf-8") as f:
        return y.safe_load(f)["version"]


def get_pending_sync():
    # type: () -> List[Dict[str, Any]]
    with open(PLATFORMS_PATH, encoding="utf-8") as f:
        platforms_cfg = yaml.safe_load(f)["platforms"]

    state = _load_sync_state()
    master_version = _load_master_version()
    pending = []

    for key, cfg in platforms_cfg.items():
        plat = state["platforms"].get(key, {})
        plat_version = plat.get("last_synced_version", "0.0.0")
        if plat_version != master_version or not plat.get("attachment_updated", False):
            pending.append({
                "key": key,
                "name": cfg["name"],
                "weight": cfg.get("weight", 0),
                "master_version": master_version,
                "platform_version": plat_version,
                "attachment_updated": plat.get("attachment_updated", False),
                "notes": plat.get("notes", ""),
                "edit_url": cfg.get("resume_edit_url", cfg.get("web_url", "")),
                "priority": _priority_label(cfg.get("weight", 0)),
            })

    pending.sort(key=lambda x: -x["weight"])
    return pending


def _priority_label(weight: float) -> str:
    if weight >= 0.35:
        return "高"
    if weight >= 0.1:
        return "中"
    return "低"


def mark_synced(platform: str, attachment: bool = True, notes: str = "") -> str:
    with open(PLATFORMS_PATH, encoding="utf-8") as f:
        platforms = yaml.safe_load(f)["platforms"]

    if platform not in platforms:
        raise ValueError(f"未知平台: {platform}")

    state = _load_sync_state()
    master_version = _load_master_version()
    state["master_version"] = master_version
    state["platforms"][platform] = {
        "last_synced_version": master_version,
        "last_synced_at": date.today().isoformat(),
        "attachment_updated": attachment,
        "notes": notes,
    }
    _save_sync_state(state)
    return f"已标记 {platforms[platform]['name']} 同步完成（v{master_version}）"
