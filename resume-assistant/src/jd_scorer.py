import re
from typing import Any, Dict, List, Optional

import yaml

from src.paths import PROFILES_PATH


class ScoreResult(object):
    def __init__(self, profile, profile_name, score, matched_must, matched_nice, excluded, recommendation):
        self.profile = profile
        self.profile_name = profile_name
        self.score = score
        self.matched_must = matched_must
        self.matched_nice = matched_nice
        self.excluded = excluded
        self.recommendation = recommendation


def _normalize(text: str) -> str:
    return text.lower().replace(" ", "")


def score_jd(jd_text, profile_key=None):
    # type: (str, Optional[str]) -> List[ScoreResult]
    with open(PROFILES_PATH, encoding="utf-8") as f:
        profiles = yaml.safe_load(f)["profiles"]  # type: Dict[str, Any]

    if profile_key:
        if profile_key not in profiles:
            raise ValueError(f"未知方向: {profile_key}")
        profiles = {profile_key: profiles[profile_key]}

    jd_norm = _normalize(jd_text)
    results = []

    for key, cfg in profiles.items():
        must = cfg.get("must_have", [])
        nice = cfg.get("nice_to_have", [])
        exclude = cfg.get("exclude", [])

        matched_must = [k for k in must if _normalize(k) in jd_norm]
        matched_nice = [k for k in nice if _normalize(k) in jd_norm]
        excluded = [k for k in exclude if _normalize(k) in jd_norm]

        must_ratio = len(matched_must) / max(len(must), 1)
        nice_ratio = len(matched_nice) / max(len(nice), 1)
        raw = must_ratio * 70 + nice_ratio * 30
        if excluded:
            raw *= 0.3
        score = min(100, int(raw))

        if excluded:
            rec = "跳过 — 命中排除项"
        elif score >= 75:
            rec = "强烈推荐投递"
        elif score >= 55:
            rec = "可考虑投递"
        elif score >= 35:
            rec = "匹配度一般，谨慎投递"
        else:
            rec = "不建议投递"

        results.append(ScoreResult(
            profile=key,
            profile_name=cfg["name"],
            score=score,
            matched_must=matched_must,
            matched_nice=matched_nice,
            excluded=excluded,
            recommendation=rec,
        ))

    results.sort(key=lambda r: -r.score)
    return results


def format_score_report(jd_text: str, company: str = "", title: str = "") -> str:
    results = score_jd(jd_text)
    header = []
    if company or title:
        header.append(f"岗位: {company} — {title}")
    header.append(f"JD 字数: {len(jd_text)}")
    header.append("")
    lines = header

    for r in results:
        lines.append(f"【{r.profile_name}】{r.score} 分 — {r.recommendation}")
        if r.matched_must:
            lines.append(f"  核心匹配: {', '.join(r.matched_must)}")
        if r.matched_nice:
            lines.append(f"  加分项: {', '.join(r.matched_nice)}")
        if r.excluded:
            lines.append(f"  排除命中: {', '.join(r.excluded)}")
        lines.append("")

    best = results[0]
    lines.append(f"建议方向: {best.profile_name}（{best.score} 分）")
    return "\n".join(lines)


def extract_jd_from_file(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()
