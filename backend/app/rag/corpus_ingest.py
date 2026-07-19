"""V5.0 — 语料 Ingest：PDF/TXT/HTML → manifest + scale KB 文档。"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
CORPUS_DIR = DATA_DIR / "corpus"
RAW_DIR = CORPUS_DIR / "raw"
DEFAULT_MANIFEST_PATH = CORPUS_DIR / "manifest.json"
DEFAULT_EXTRACTED_DIR = CORPUS_DIR / "extracted"
DEFAULT_SCALE_KB_PATH = DATA_DIR / "teller_kb_scale.json"
DEFAULT_SCALE_CHUNKS_PATH = DATA_DIR / "teller_kb_scale_chunks.json"
DEFAULT_SCALE_EMBEDDINGS_PATH = DATA_DIR / "teller_kb_scale_embeddings.json"
DEFAULT_SCALE_CHROMA_PATH = DATA_DIR / "chroma_teller_scale"
DEFAULT_SCALE_CHROMA_COLLECTION = "teller_kb_scale"

CATEGORY_DIRS = {
    "regulatory": "regulatory",
    "guide": "guide",
    "wealth": "wealth_pdf",
}

SUPPORTED_SUFFIXES = {".pdf", ".txt", ".html", ".htm"}

# 单篇过长时按页组分片，避免单条 content 过大
MAX_DOC_CHARS = 40_000
PAGES_PER_SHARD = 20


@dataclass
class ManifestEntry:
    doc_id: str
    title: str
    category: str
    source_path: str
    source_type: str
    status: str
    page_count: int = 0
    char_count: int = 0
    shard_index: Optional[int] = None
    shard_count: Optional[int] = None
    error: Optional[str] = None
    keywords: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def corpus_raw_dir() -> Path:
    return RAW_DIR


def _slugify_stem(stem: str, max_len: int = 40) -> str:
    text = stem.strip()
    text = re.sub(r"\s+", "_", text)
    text = re.sub(r"[^\w\u4e00-\u9fff\-]+", "", text, flags=re.UNICODE)
    if not text:
        text = "doc"
    return text[:max_len]


def _stable_doc_id(category: str, relative_path: str, shard_index: int = 0) -> str:
    digest = hashlib.sha1(f"{category}:{relative_path}:{shard_index}".encode("utf-8")).hexdigest()[:8]
    prefix = {
        "regulatory": "reg",
        "guide": "guide",
        "wealth": "wealth",
    }.get(category, "doc")
    stem = _slugify_stem(Path(relative_path).stem)
    base = f"{prefix}_{stem}_{digest}"
    if shard_index > 0:
        return f"{base}_p{shard_index}"
    return base


def _clean_text(text: str) -> str:
    # PDF 抽取偶发 surrogate，写入 UTF-8 JSON 会炸
    text = text.encode("utf-8", errors="ignore").decode("utf-8", errors="ignore")
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def extract_pdf_pages(path: Path) -> Tuple[List[str], Optional[str]]:
    """返回 (每页文本列表, error)。成功时 error 为 None。"""
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover
        return [], f"缺少依赖 pypdf: {exc}"

    try:
        reader = PdfReader(str(path))
        pages: List[str] = []
        for page in reader.pages:
            raw = page.extract_text() or ""
            pages.append(_clean_text(raw))
        return pages, None
    except Exception as exc:  # noqa: BLE001
        return [], f"PDF 解析失败: {exc}"


def extract_text_file(path: Path) -> Tuple[str, Optional[str]]:
    try:
        raw = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        try:
            raw = path.read_text(encoding="gb18030")
        except Exception as exc:  # noqa: BLE001
            return "", f"文本读取失败: {exc}"
    except Exception as exc:  # noqa: BLE001
        return "", f"文本读取失败: {exc}"
    return _clean_text(raw), None


def extract_html_file(path: Path) -> Tuple[str, Optional[str]]:
    text, err = extract_text_file(path)
    if err:
        return "", err
    # 轻量去标签，避免引入额外依赖
    text = re.sub(r"(?is)<script.*?>.*?</script>", " ", text)
    text = re.sub(r"(?is)<style.*?>.*?</style>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = re.sub(r"&nbsp;", " ", text)
    text = re.sub(r"&amp;", "&", text)
    text = re.sub(r"&lt;", "<", text)
    text = re.sub(r"&gt;", ">", text)
    return _clean_text(text), None


def _guess_keywords(title: str, category: str, content: str) -> List[str]:
    seeds = {
        "regulatory": ["监管", "办法", "规定", "反洗钱", "账户"],
        "guide": ["指南", "开户", "信用卡", "柜面", "业务"],
        "wealth": ["理财", "产品说明书", "风险", "收益率", "投资"],
    }.get(category, [])
    found: List[str] = []
    blob = f"{title}\n{content[:2000]}"
    for kw in seeds:
        if kw in blob and kw not in found:
            found.append(kw)
    # 标题里拆出短词
    for part in re.split(r"[\s_\-—－]+", title):
        part = part.strip()
        if 2 <= len(part) <= 12 and part not in found:
            found.append(part)
        if len(found) >= 8:
            break
    return found[:8]


def _shard_pages(pages: List[str], max_chars: int = MAX_DOC_CHARS) -> List[str]:
    """将页面文本合并为若干分片，每片不超过 max_chars。"""
    if not pages:
        return []
    shards: List[str] = []
    buf: List[str] = []
    buf_len = 0
    page_in_buf = 0
    for page in pages:
        piece = page.strip()
        if not piece:
            continue
        extra = len(piece) + (2 if buf else 0)
        if buf and (buf_len + extra > max_chars or page_in_buf >= PAGES_PER_SHARD):
            shards.append("\n\n".join(buf))
            buf = []
            buf_len = 0
            page_in_buf = 0
        buf.append(piece)
        buf_len += extra
        page_in_buf += 1
    if buf:
        shards.append("\n\n".join(buf))
    return shards or ["\n\n".join(p for p in pages if p.strip())]


def iter_raw_files(raw_dir: Optional[Path] = None) -> Iterable[Tuple[str, Path]]:
    base = raw_dir or RAW_DIR
    for category, dirname in CATEGORY_DIRS.items():
        folder = base / dirname
        if not folder.is_dir():
            continue
        for path in sorted(folder.rglob("*")):
            if not path.is_file():
                continue
            if path.name.startswith("."):
                continue
            if path.suffix.lower() not in SUPPORTED_SUFFIXES:
                continue
            yield category, path


def ingest_file(
    category: str,
    path: Path,
    *,
    raw_root: Path,
) -> Tuple[List[Dict[str, Any]], List[ManifestEntry]]:
    """解析单个文件，返回 (kb_docs, manifest_entries)。"""
    rel = path.relative_to(raw_root).as_posix()
    suffix = path.suffix.lower()
    title = path.stem.strip() or path.name
    docs: List[Dict[str, Any]] = []
    entries: List[ManifestEntry] = []

    if suffix == ".pdf":
        pages, err = extract_pdf_pages(path)
        if err:
            entries.append(
                ManifestEntry(
                    doc_id=_stable_doc_id(category, rel),
                    title=title,
                    category=category,
                    source_path=rel,
                    source_type="pdf",
                    status="failed",
                    error=err,
                )
            )
            return docs, entries
        shards = _shard_pages(pages)
        if not any(s.strip() for s in shards):
            entries.append(
                ManifestEntry(
                    doc_id=_stable_doc_id(category, rel),
                    title=title,
                    category=category,
                    source_path=rel,
                    source_type="pdf",
                    status="failed",
                    page_count=len(pages),
                    error="未抽取到可用文本（可能是扫描件，需 OCR）",
                )
            )
            return docs, entries
        shard_count = len(shards)
        for idx, content in enumerate(shards):
            doc_id = _stable_doc_id(category, rel, idx)
            shard_title = title if shard_count == 1 else f"{title}（第{idx + 1}/{shard_count}部分）"
            keywords = _guess_keywords(title, category, content)
            docs.append(
                {
                    "id": doc_id,
                    "title": shard_title,
                    "category": category,
                    "keywords": keywords,
                    "content": content,
                    "source_path": rel,
                    "source_type": "pdf",
                }
            )
            entries.append(
                ManifestEntry(
                    doc_id=doc_id,
                    title=shard_title,
                    category=category,
                    source_path=rel,
                    source_type="pdf",
                    status="ok",
                    page_count=len(pages),
                    char_count=len(content),
                    shard_index=idx if shard_count > 1 else None,
                    shard_count=shard_count if shard_count > 1 else None,
                    keywords=keywords,
                )
            )
        return docs, entries

    if suffix in {".html", ".htm"}:
        content, err = extract_html_file(path)
        source_type = "html"
    else:
        content, err = extract_text_file(path)
        source_type = "txt"

    if err or not content:
        entries.append(
            ManifestEntry(
                doc_id=_stable_doc_id(category, rel),
                title=title,
                category=category,
                source_path=rel,
                source_type=source_type,
                status="failed",
                error=err or "空文本",
            )
        )
        return docs, entries

    doc_id = _stable_doc_id(category, rel)
    keywords = _guess_keywords(title, category, content)
    docs.append(
        {
            "id": doc_id,
            "title": title,
            "category": category,
            "keywords": keywords,
            "content": content,
            "source_path": rel,
            "source_type": source_type,
        }
    )
    entries.append(
        ManifestEntry(
            doc_id=doc_id,
            title=title,
            category=category,
            source_path=rel,
            source_type=source_type,
            status="ok",
            char_count=len(content),
            keywords=keywords,
        )
    )
    return docs, entries


def write_extracted_texts(
    docs: List[Dict[str, Any]],
    extracted_dir: Path = DEFAULT_EXTRACTED_DIR,
) -> None:
    extracted_dir.mkdir(parents=True, exist_ok=True)
    for doc in docs:
        out = extracted_dir / f"{doc['id']}.txt"
        header = f"# {doc.get('title', '')}\n# category={doc.get('category')}\n# source={doc.get('source_path')}\n\n"
        out.write_text(header + str(doc.get("content", "")), encoding="utf-8")


def build_manifest_payload(
    entries: List[ManifestEntry],
    *,
    scale_kb_path: Path,
) -> Dict[str, Any]:
    ok = [e for e in entries if e.status == "ok"]
    failed = [e for e in entries if e.status != "ok"]
    by_category: Dict[str, int] = {}
    for e in ok:
        by_category[e.category] = by_category.get(e.category, 0) + 1
    return {
        "version": "5.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "scale_kb_path": str(scale_kb_path.as_posix()),
        "summary": {
            "documents_ok": len(ok),
            "documents_failed": len(failed),
            "by_category": by_category,
            "total_chars": sum(e.char_count for e in ok),
        },
        "documents": [e.to_dict() for e in entries],
    }


def ingest_corpus(
    *,
    raw_dir: Optional[Path] = None,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    scale_kb_path: Path = DEFAULT_SCALE_KB_PATH,
    extracted_dir: Path = DEFAULT_EXTRACTED_DIR,
    include_demo_kb: bool = False,
    demo_kb_path: Optional[Path] = None,
    write_extracted: bool = True,
) -> Dict[str, Any]:
    """扫描 raw/，生成 manifest + teller_kb_scale.json。"""
    root = raw_dir or RAW_DIR
    if not root.is_dir():
        raise FileNotFoundError(f"语料目录不存在: {root}")

    all_docs: List[Dict[str, Any]] = []
    all_entries: List[ManifestEntry] = []

    if include_demo_kb:
        demo_path = demo_kb_path or (DATA_DIR / "teller_kb.json")
        if demo_path.is_file():
            with demo_path.open(encoding="utf-8") as f:
                demo_docs = json.load(f)
            for doc in demo_docs:
                all_docs.append(doc)
                all_entries.append(
                    ManifestEntry(
                        doc_id=str(doc["id"]),
                        title=str(doc.get("title", doc["id"])),
                        category=str(doc.get("category", "demo")),
                        source_path="data/teller_kb.json",
                        source_type="json",
                        status="ok",
                        char_count=len(str(doc.get("content", ""))),
                        keywords=[str(k) for k in doc.get("keywords", [])],
                    )
                )

    file_count = 0
    for category, path in iter_raw_files(root):
        file_count += 1
        docs, entries = ingest_file(category, path, raw_root=root)
        all_docs.extend(docs)
        all_entries.extend(entries)
        for entry in entries:
            if entry.status == "ok":
                logger.info("ingest ok: %s (%s chars)", entry.source_path, entry.char_count)
            else:
                logger.warning("ingest failed: %s — %s", entry.source_path, entry.error)

    if file_count == 0 and not include_demo_kb:
        raise FileNotFoundError(f"未在 {root} 下找到 PDF/TXT/HTML 文件")

    scale_kb_path.parent.mkdir(parents=True, exist_ok=True)
    with scale_kb_path.open("w", encoding="utf-8") as f:
        json.dump(all_docs, f, ensure_ascii=False, indent=2)

    if write_extracted:
        # 仅写成功解析的 corpus 文档
        write_extracted_texts(
            [d for d in all_docs if d.get("source_type") in ("pdf", "txt", "html")],
            extracted_dir,
        )

    manifest = build_manifest_payload(all_entries, scale_kb_path=scale_kb_path)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with manifest_path.open("w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)

    return {
        "manifest_path": str(manifest_path),
        "scale_kb_path": str(scale_kb_path),
        "document_count": len(all_docs),
        "ok": manifest["summary"]["documents_ok"],
        "failed": manifest["summary"]["documents_failed"],
        "by_category": manifest["summary"]["by_category"],
        "manifest": manifest,
    }
