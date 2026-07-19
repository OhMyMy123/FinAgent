"""V5.6 — 语义缓存（embedding 相似度 + user/scene 隔离 + TTL）。"""

from __future__ import annotations

import json
import logging
import math
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import app.config as config_mod

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_entries: List["CacheEntry"] = []
_hits = 0
_misses = 0
_stores = 0


# 允许缓存的已完成工作流（账单类 anomaly 等）；HITL 类仍由 should_cache_result 排除
CACHEABLE_WORKFLOW_IDS = frozenset(
    {
        "anomaly_detection",
        "installment_plan",
    }
)

_CACHE_FILLERS = (
    "请问",
    "帮我",
    "麻烦",
    "一下",
    "看看",
    "看下",
    "查一下",
    "查询一下",
    "说下",
    "告诉我",
)


def normalize_cache_query(text: str) -> str:
    """账单近义问归一化：去口语 + 年月/本月→YYYY-MM，便于命中。"""
    t = (text or "").strip()
    if not t:
        return ""
    for filler in _CACHE_FILLERS:
        t = t.replace(filler, "")
    t = (
        t.replace("这个月", "本月")
        .replace("这月", "本月")
        .replace("当月", "本月")
        .replace("信用卡账单", "账单")
        .replace("信用卡", "")
    )
    # 26年5月 / 2026年5月份 → 2026-05
    def _ym(m: re.Match[str]) -> str:
        yy = m.group(1)
        mm = int(m.group(2))
        year = yy if len(yy) == 4 else f"20{yy}"
        return f"{year}-{mm:02d}"

    t = re.sub(r"(20\d{2}|\d{2})年\s*0?(\d{1,2})月(?:份)?", _ym, t)
    try:
        from app.workflows.context import DEFAULT_MONTH

        month = DEFAULT_MONTH
    except Exception:  # noqa: BLE001
        month = "2026-05"
    t = t.replace("本月", month)
    t = re.sub(r"^(查|查询|看)+", "", t)
    t = re.sub(r"[\s\?？。！!,，、]+", "", t)
    return t.lower()


@dataclass
class CacheEntry:
    user_id: str
    scene: str
    message: str
    embedding: List[float]
    reply: str
    mode: str = "mock"
    tool_calls: List[Dict[str, Any]] = field(default_factory=list)
    citations: List[Dict[str, Any]] = field(default_factory=list)
    guard_passed: bool = True
    guard_notes: str = ""
    workflow_id: Optional[str] = None
    workflow_name: Optional[str] = None
    agents_used: List[str] = field(default_factory=list)
    routing_method: Optional[str] = None
    routing_reason: Optional[str] = None
    normalized_message: str = ""
    created_at: float = 0.0
    expires_at: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CacheEntry":
        msg = str(data.get("message") or "")
        return cls(
            user_id=str(data.get("user_id") or "anonymous"),
            scene=str(data.get("scene") or ""),
            message=msg,
            embedding=[float(x) for x in (data.get("embedding") or [])],
            reply=str(data.get("reply") or ""),
            mode=str(data.get("mode") or "mock"),
            tool_calls=list(data.get("tool_calls") or []),
            citations=list(data.get("citations") or []),
            guard_passed=bool(data.get("guard_passed", True)),
            guard_notes=str(data.get("guard_notes") or ""),
            workflow_id=data.get("workflow_id"),
            workflow_name=data.get("workflow_name"),
            agents_used=list(data.get("agents_used") or []),
            routing_method=data.get("routing_method"),
            routing_reason=data.get("routing_reason"),
            normalized_message=str(data.get("normalized_message") or normalize_cache_query(msg)),
            created_at=float(data.get("created_at") or 0),
            expires_at=float(data.get("expires_at") or 0),
        )


def _ttl_for_scene(scene: str) -> int:
    s = config_mod.settings
    if scene == "teller":
        return max(1, int(s.semantic_cache_ttl_teller_seconds))
    if scene in ("credit_card",):
        return max(1, int(s.semantic_cache_ttl_bill_seconds))
    return max(1, int(s.semantic_cache_ttl_seconds))


def _cosine(a: List[float], b: List[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        na += x * x
        nb += y * y
    if na <= 0 or nb <= 0:
        return 0.0
    return dot / (math.sqrt(na) * math.sqrt(nb))


def _embed(text: str) -> List[float]:
    from app.rag.embedder import get_embedder

    return list(get_embedder().embed_query(text))


def _redis_key(user_id: str, scene: str) -> str:
    return f"finagent:semcache:{user_id}:{scene}"


def _load_bucket(user_id: str, scene: str) -> List[CacheEntry]:
    from app.checkpoint import _get_redis

    client = _get_redis()
    if client is None:
        now = time.time()
        return [
            e
            for e in _entries
            if e.user_id == user_id and e.scene == scene and e.expires_at > now
        ]
    try:
        raw = client.get(_redis_key(user_id, scene))
        if not raw:
            return []
        items = json.loads(raw)
        now = time.time()
        return [
            CacheEntry.from_dict(item)
            for item in items
            if float(item.get("expires_at") or 0) > now
        ]
    except Exception as exc:  # noqa: BLE001
        logger.debug("semantic cache redis load failed: %s", exc)
        return []


def _save_bucket(user_id: str, scene: str, entries: List[CacheEntry]) -> None:
    from app.checkpoint import _get_redis

    max_entries = max(1, int(config_mod.settings.semantic_cache_max_entries))
    trimmed = entries[-max_entries:]
    client = _get_redis()
    if client is None:
        with _lock:
            others = [e for e in _entries if not (e.user_id == user_id and e.scene == scene)]
            _entries[:] = others + trimmed
            if len(_entries) > max_entries * 4:
                now = time.time()
                _entries[:] = [e for e in _entries if e.expires_at > now][-max_entries * 2 :]
        return
    try:
        ttl = _ttl_for_scene(scene)
        payload = json.dumps([e.to_dict() for e in trimmed], ensure_ascii=False)
        client.setex(_redis_key(user_id, scene), ttl, payload)
    except Exception as exc:  # noqa: BLE001
        logger.debug("semantic cache redis save failed: %s", exc)


def clear_semantic_cache() -> None:
    """清空内存桶 + Redis `finagent:semcache:*`（避免单测脏数据污染真人会话）。"""
    global _hits, _misses, _stores
    with _lock:
        _entries.clear()
        _hits = 0
        _misses = 0
        _stores = 0
    try:
        from app.checkpoint import _get_redis

        client = _get_redis()
        if client is not None:
            keys = list(client.scan_iter(match="finagent:semcache:*", count=200))
            if keys:
                client.delete(*keys)
    except Exception as exc:  # noqa: BLE001
        logger.debug("semantic cache redis clear failed: %s", exc)


def cache_stats() -> Dict[str, Any]:
    with _lock:
        return {
            "enabled": bool(config_mod.settings.semantic_cache_enabled),
            "hits": _hits,
            "misses": _misses,
            "stores": _stores,
            "memory_entries": len(_entries),
            "similarity_threshold": config_mod.settings.semantic_cache_similarity,
        }


def _hit_payload(entry: "CacheEntry", score: float) -> Dict[str, Any]:
    global _hits
    with _lock:
        _hits += 1
    payload: Dict[str, Any] = {
        "reply": entry.reply,
        "mode": entry.mode,
        "tool_calls": entry.tool_calls,
        "citations": entry.citations,
        "guard_passed": entry.guard_passed,
        "guard_notes": entry.guard_notes or f"semantic_cache hit score={score:.3f}",
        "cache_hit": True,
        "cache_score": round(score, 4),
        "handoff": False,
        "awaiting_confirmation": False,
    }
    if entry.workflow_id:
        payload["workflow_id"] = entry.workflow_id
    if entry.workflow_name:
        payload["workflow_name"] = entry.workflow_name
    if entry.agents_used:
        payload["agents_used"] = entry.agents_used
    if entry.routing_method:
        payload["routing_method"] = entry.routing_method
    if entry.routing_reason:
        payload["routing_reason"] = entry.routing_reason
    return payload


def lookup_semantic_cache(
    message: str,
    *,
    user_id: str,
    scene: str,
) -> Optional[Dict[str, Any]]:
    """命中则返回可直接用于 ChatResponse 的字段；未命中返回 None。"""
    global _misses
    if not config_mod.settings.semantic_cache_enabled:
        return None
    uid = (user_id or "anonymous").strip() or "anonymous"
    scene_id = (scene or "").strip() or "auto"
    if not message.strip():
        return None

    norm = normalize_cache_query(message)
    bucket = _load_bucket(uid, scene_id)

    # 1) 归一化后完全一致 → 直接命中（解决「本月」vs「2026-05」）
    if norm:
        for entry in bucket:
            entry_norm = entry.normalized_message or normalize_cache_query(entry.message)
            if entry_norm and entry_norm == norm:
                return _hit_payload(entry, 1.0)

    # 2) 对归一化文本做 embedding 相似度
    embed_text = norm or message
    try:
        query_emb = _embed(embed_text)
    except Exception as exc:  # noqa: BLE001
        logger.debug("semantic cache embed failed: %s", exc)
        with _lock:
            _misses += 1
        return None

    threshold = float(config_mod.settings.semantic_cache_similarity)
    best: Optional[Tuple[float, CacheEntry]] = None
    for entry in bucket:
        score = _cosine(query_emb, entry.embedding)
        if score >= threshold and (best is None or score > best[0]):
            best = (score, entry)

    if best is None:
        with _lock:
            _misses += 1
        return None

    score, entry = best
    return _hit_payload(entry, score)


def store_semantic_cache(
    message: str,
    *,
    user_id: str,
    scene: str,
    reply: str,
    mode: str = "mock",
    tool_calls: Optional[List[Any]] = None,
    citations: Optional[List[Any]] = None,
    guard_passed: bool = True,
    guard_notes: str = "",
    workflow_id: Optional[str] = None,
    workflow_name: Optional[str] = None,
    agents_used: Optional[List[str]] = None,
    routing_method: Optional[str] = None,
    routing_reason: Optional[str] = None,
) -> bool:
    """写入缓存；不适合缓存的结果返回 False。"""
    global _stores
    if not config_mod.settings.semantic_cache_enabled:
        return False
    if not guard_passed or not reply.strip() or not message.strip():
        return False

    uid = (user_id or "anonymous").strip() or "anonymous"
    scene_id = (scene or "").strip() or "auto"
    serialized_tools: List[Dict[str, Any]] = []
    for tc in tool_calls or []:
        if hasattr(tc, "model_dump"):
            serialized_tools.append(tc.model_dump())
        elif isinstance(tc, dict):
            serialized_tools.append(tc)

    serialized_citations: List[Dict[str, Any]] = []
    for c in citations or []:
        if hasattr(c, "model_dump"):
            serialized_citations.append(c.model_dump())
        elif isinstance(c, dict):
            serialized_citations.append(c)

    norm = normalize_cache_query(message)
    embed_text = norm or message
    try:
        emb = _embed(embed_text)
    except Exception as exc:  # noqa: BLE001
        logger.debug("semantic cache store embed failed: %s", exc)
        return False

    now = time.time()
    entry = CacheEntry(
        user_id=uid,
        scene=scene_id,
        message=message,
        embedding=emb,
        reply=reply,
        mode=mode,
        tool_calls=serialized_tools,
        citations=serialized_citations,
        guard_passed=guard_passed,
        guard_notes=guard_notes,
        workflow_id=str(workflow_id) if workflow_id else None,
        workflow_name=str(workflow_name) if workflow_name else None,
        agents_used=[str(a) for a in (agents_used or [])],
        routing_method=str(routing_method) if routing_method else None,
        routing_reason=str(routing_reason) if routing_reason else None,
        normalized_message=norm,
        created_at=now,
        expires_at=now + _ttl_for_scene(scene_id),
    )
    bucket = _load_bucket(uid, scene_id)
    bucket.append(entry)
    _save_bucket(uid, scene_id, bucket)
    with _lock:
        _stores += 1
    return True


def should_cache_result(result: Dict[str, Any]) -> bool:
    if result.get("awaiting_confirmation"):
        return False
    if result.get("handoff"):
        return False
    if result.get("cache_hit"):
        return False
    if not result.get("guard_passed", True):
        return False
    wf_id = result.get("workflow_id")
    if wf_id and str(wf_id) not in CACHEABLE_WORKFLOW_IDS:
        # due_date_change 等含 HITL/写操作，默认不缓存
        return False
    return True
