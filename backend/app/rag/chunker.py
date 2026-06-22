"""V4.1.0 — 柜员知识库文档切块"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.rag.models import KnowledgeChunk

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DEFAULT_KB_PATH = DATA_DIR / "teller_kb.json"
DEFAULT_CHUNKS_PATH = DATA_DIR / "teller_kb_chunks.json"

DEFAULT_MAX_CHARS = 480
DEFAULT_OVERLAP = 48


def _split_paragraphs(text: str) -> List[str]:
    parts = [p.strip() for p in re.split(r"\n\s*\n+", text.strip()) if p.strip()]
    return parts or [text.strip()]


def _split_long_text(text: str, max_chars: int, overlap: int) -> List[str]:
    if len(text) <= max_chars:
        return [text]

    segments: List[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + max_chars)
        if end < len(text):
            window = text[start:end]
            break_at = max(window.rfind("。"), window.rfind("；"), window.rfind("\n"))
            if break_at > max_chars // 3:
                end = start + break_at + 1
        piece = text[start:end].strip()
        if piece:
            segments.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return segments or [text]


def build_chunks_from_document(
    doc: Dict[str, Any],
    *,
    max_chars: int = DEFAULT_MAX_CHARS,
    overlap: int = DEFAULT_OVERLAP,
) -> List[KnowledgeChunk]:
    doc_id = str(doc["id"])
    title = str(doc.get("title", doc_id))
    category = str(doc.get("category", ""))
    keywords = [str(k) for k in doc.get("keywords", [])]
    content = str(doc.get("content", "")).strip()

    paragraphs = _split_paragraphs(content)
    raw_segments: List[str] = []
    for para in paragraphs:
        raw_segments.extend(_split_long_text(para, max_chars, overlap))

    if not raw_segments:
        raw_segments = [content]

    chunks: List[KnowledgeChunk] = []
    cursor = 0
    for index, segment in enumerate(raw_segments):
        pos = content.find(segment, cursor)
        if pos < 0:
            pos = cursor
        char_start = pos
        char_end = pos + len(segment)
        cursor = char_end
        chunk_id = f"{doc_id}#{index}"
        chunks.append(
            KnowledgeChunk(
                doc_id=doc_id,
                chunk_id=chunk_id,
                title=title,
                category=category,
                content=segment,
                keywords=list(keywords),
                chunk_index=index,
                char_start=char_start,
                char_end=char_end,
            )
        )
    return chunks


def build_chunks_from_documents(
    documents: List[Dict[str, Any]],
    *,
    max_chars: int = DEFAULT_MAX_CHARS,
    overlap: int = DEFAULT_OVERLAP,
) -> List[KnowledgeChunk]:
    chunks: List[KnowledgeChunk] = []
    for doc in documents:
        chunks.extend(build_chunks_from_document(doc, max_chars=max_chars, overlap=overlap))
    return chunks


def load_source_documents(kb_path: Optional[Path] = None) -> List[Dict[str, Any]]:
    path = kb_path or DEFAULT_KB_PATH
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError(f"知识库格式错误: {path}")
    return data


def write_chunks_file(
    chunks: List[KnowledgeChunk],
    output_path: Optional[Path] = None,
) -> Path:
    path = output_path or DEFAULT_CHUNKS_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = [c.to_dict() for c in chunks]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return path


def build_and_save_chunks(
    kb_path: Optional[Path] = None,
    output_path: Optional[Path] = None,
    *,
    max_chars: int = DEFAULT_MAX_CHARS,
    overlap: int = DEFAULT_OVERLAP,
) -> List[KnowledgeChunk]:
    docs = load_source_documents(kb_path)
    chunks = build_chunks_from_documents(docs, max_chars=max_chars, overlap=overlap)
    write_chunks_file(chunks, output_path)
    return chunks


@lru_cache(maxsize=1)
def load_chunks(chunks_path: Optional[str] = None) -> tuple[KnowledgeChunk, ...]:
    path = Path(chunks_path) if chunks_path else DEFAULT_CHUNKS_PATH
    if path.is_file():
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        return tuple(KnowledgeChunk(**item) for item in raw)

    docs = load_source_documents()
    built = build_chunks_from_documents(docs)
    try:
        write_chunks_file(built, path)
    except OSError:
        pass
    return tuple(built)


def clear_chunk_cache() -> None:
    load_chunks.cache_clear()
