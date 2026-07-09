"""V4.1.6 — 柜员 RAG Grounding Guard（回复须锚定于检索 chunk）"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set

import app.config as config_mod
from app.schemas import ToolCallRecord

DISCLAIMER_FALLBACK = "以上内容来自内部业务手册，具体操作以最新制度及主管复核为准。"

HARD_CLAIM_PATTERNS = [
    re.compile(r"\d+\s*天"),
    re.compile(r"\d+\s*个工作日"),
    re.compile(r"\d+\s*万"),
    re.compile(r"\d+(?:\.\d+)?\s*元"),
    re.compile(r"[一二三四五六七八九十百千万]+万"),
]


@dataclass
class GroundingResult:
    passed: bool
    score: float = 1.0
    violations: List[str] = field(default_factory=list)
    safe_reply: str = ""

    @property
    def notes(self) -> str:
        return "；".join(self.violations)


def grounding_enabled() -> bool:
    return bool(config_mod.settings.rag_grounding_enabled)


def _strip_guard_noise(text: str) -> str:
    cleaned = text
    for marker in ("【来源：", "以上内容来自内部业务手册"):
        if marker in cleaned:
            cleaned = cleaned.split(marker)[0]
    return cleaned.strip()


def _collect_rag_documents(
    tool_calls: List[ToolCallRecord],
    citations: Optional[List[dict]] = None,
) -> List[Dict[str, Any]]:
    docs: List[Dict[str, Any]] = []
    seen: set[str] = set()

    for tc in tool_calls:
        if tc.name != "search_teller_knowledge":
            continue
        meta = tc.rag_meta or {}
        for doc in meta.get("top_documents") or []:
            cid = str(doc.get("chunk_id") or doc.get("id") or "")
            if cid and cid not in seen:
                seen.add(cid)
                docs.append(doc)

    for cite in citations or []:
        cid = str(cite.get("chunk_id") or cite.get("id") or "")
        if not cid or cid in seen:
            continue
        seen.add(cid)
        docs.append(
            {
                "chunk_id": cid,
                "title": cite.get("title", ""),
                "content": cite.get("snippet") or cite.get("content") or "",
            }
        )
    return docs


def _retrieved_chunk_ids(tool_calls: List[ToolCallRecord]) -> Set[str]:
    ids: Set[str] = set()
    for tc in tool_calls:
        if tc.name != "search_teller_knowledge":
            continue
        meta = tc.rag_meta or {}
        for cid in meta.get("top_chunk_ids") or []:
            if cid:
                ids.add(str(cid))
    return ids


def _cited_chunk_ids(citations: Optional[List[dict]]) -> Set[str]:
    ids: Set[str] = set()
    for cite in citations or []:
        cid = cite.get("chunk_id") or cite.get("id")
        if cid:
            ids.add(str(cid))
    return ids


def extract_hard_claims(text: str) -> List[str]:
    body = _strip_guard_noise(text)
    claims: List[str] = []
    for pattern in HARD_CLAIM_PATTERNS:
        for match in pattern.finditer(body):
            claim = match.group(0).strip()
            if claim and claim not in claims:
                claims.append(claim)
    return claims


def _claim_supported(claim: str, corpus: str) -> bool:
    normalized_corpus = corpus.replace(" ", "")
    normalized_claim = claim.replace(" ", "")

    if normalized_claim in normalized_corpus:
        return True

    digits = re.findall(r"\d+", normalized_claim)
    if digits:
        num = digits[0]
        if num in normalized_corpus:
            if "天" in normalized_claim and ("天" in normalized_corpus or "工作日" in normalized_corpus):
                return num in normalized_corpus
            if "万" in normalized_claim and "万" in normalized_corpus:
                return True
            if "元" in normalized_claim and "元" in normalized_corpus:
                return True
    return False


def compute_grounding_overlap(reply: str, corpus: str) -> float:
    body = _strip_guard_noise(reply)
    tokens = [t for t in re.split(r"[\s，。！？、；：""''（）\n]+", body) if len(t) >= 2]
    if not tokens:
        return 1.0
    hits = sum(1 for t in tokens if t in corpus)
    return hits / len(tokens)


def build_grounded_teller_reply(
    tool_calls: List[ToolCallRecord],
    citations: Optional[List[dict]],
    disclaimer: str,
) -> str:
    docs = _collect_rag_documents(tool_calls, citations)
    if not docs:
        summary = tool_calls[0].result_summary if tool_calls else "未检索到知识库"
        return f"根据业务手册检索结果：{summary}\n\n【来源：业务手册检索】\n\n{disclaimer}"

    top = docs[0]
    title = top.get("title", "业务手册")
    content = top.get("content") or top.get("snippet") or ""
    cite = f"【来源：{title}】"
    return f"**{title}**\n{content}\n\n{cite}\n\n{disclaimer}"


def validate_rag_grounding(
    reply: str,
    tool_calls: List[ToolCallRecord],
    citations: Optional[List[dict]] = None,
    *,
    min_overlap: Optional[float] = None,
    disclaimer: str = "",
) -> GroundingResult:
    if not grounding_enabled():
        return GroundingResult(passed=True)

    kb_calls = [tc for tc in tool_calls if tc.name == "search_teller_knowledge"]
    if not kb_calls:
        return GroundingResult(passed=True)

    docs = _collect_rag_documents(tool_calls, citations)
    if not docs:
        return GroundingResult(
            passed=False,
            score=0.0,
            violations=["Grounding：未找到可用于校验的 RAG 文档"],
            safe_reply=build_grounded_teller_reply(
                tool_calls,
                citations,
                disclaimer or DISCLAIMER_FALLBACK,
            ),
        )

    corpus = "\n".join(
        f"{d.get('title', '')}\n{d.get('content') or d.get('snippet', '')}" for d in docs
    )
    violations: List[str] = []

    retrieved_ids = _retrieved_chunk_ids(tool_calls)
    cited_ids = _cited_chunk_ids(citations)
    if cited_ids and retrieved_ids:
        mismatched = sorted(cited_ids - retrieved_ids)
        if mismatched:
            violations.append(f"Grounding：citation 与检索 chunk 不一致 {mismatched}")

    threshold = (
        min_overlap
        if min_overlap is not None
        else config_mod.settings.rag_grounding_min_overlap
    )
    overlap = compute_grounding_overlap(reply, corpus)
    if overlap < threshold:
        violations.append(
            f"Grounding：回复与知识库重叠率 {overlap:.2f} 低于阈值 {threshold:.2f}"
        )

    unsupported: List[str] = []
    for claim in extract_hard_claims(reply):
        if not _claim_supported(claim, corpus):
            unsupported.append(claim)
    if unsupported:
        violations.append(f"Grounding：回复含知识库未支持的硬性表述 {unsupported}")

    disc = disclaimer or DISCLAIMER_FALLBACK
    if violations:
        return GroundingResult(
            passed=False,
            score=overlap,
            violations=violations,
            safe_reply=build_grounded_teller_reply(tool_calls, citations, disc),
        )

    return GroundingResult(passed=True, score=overlap)
