#!/usr/bin/env python
"""V5.0 — 语料 Ingest CLI：PDF → scale KB → chunks →（可选）向量索引。"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.rag.chunker import build_and_save_chunks
from app.rag.corpus_ingest import (
    DEFAULT_MANIFEST_PATH,
    DEFAULT_SCALE_CHROMA_COLLECTION,
    DEFAULT_SCALE_CHROMA_PATH,
    DEFAULT_SCALE_CHUNKS_PATH,
    DEFAULT_SCALE_EMBEDDINGS_PATH,
    DEFAULT_SCALE_KB_PATH,
    RAW_DIR,
    ingest_corpus,
)


def _build_vectors(
    *,
    chunks_path: Path,
    embeddings_path: Path,
    chroma_path: Path,
    chroma_collection: str,
    store: str,
    provider: str,
) -> None:
    from app.rag.chroma_store import rebuild_chroma_index
    from app.rag.chunker import load_chunks
    from app.rag.embedder import get_embedder
    from app.rag.vector_store import build_vectors_for_chunks, write_embeddings_file
    import app.config as config_mod

    if provider != "auto":
        config_mod.settings.rag_embedding_provider = provider

    chunks = list(load_chunks(str(chunks_path)))
    prefer_openai = config_mod.settings.rag_embedding_provider_resolved == "openai"
    if provider == "openai":
        prefer_openai = True
    elif provider == "hash":
        prefer_openai = False

    embedder = get_embedder(prefer_openai=prefer_openai)
    vectors = build_vectors_for_chunks(chunks, embedder)

    if store in ("json", "both"):
        out = write_embeddings_file(
            chunks,
            vectors,
            provider=embedder.provider,
            model=embedder.model,
            output_path=embeddings_path,
        )
        print(f"JSON embeddings: {len(vectors)} ({embedder.provider}/{embedder.model}) -> {out}")

    if store in ("chroma", "both"):
        idx = rebuild_chroma_index(
            chunks,
            embedder,
            chroma_path=chroma_path,
            collection_name=chroma_collection,
        )
        print(
            f"Chroma: {idx.count} ({embedder.provider}/{embedder.model}) "
            f"-> {chroma_path} [{chroma_collection}]"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="V5.0 FinAgent corpus ingest (PDF → scale KB)")
    parser.add_argument("--raw-dir", type=Path, default=RAW_DIR, help="corpus/raw 目录")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST_PATH)
    parser.add_argument("--scale-kb", type=Path, default=DEFAULT_SCALE_KB_PATH)
    parser.add_argument("--scale-chunks", type=Path, default=DEFAULT_SCALE_CHUNKS_PATH)
    parser.add_argument("--scale-embeddings", type=Path, default=DEFAULT_SCALE_EMBEDDINGS_PATH)
    parser.add_argument("--chroma-path", type=Path, default=DEFAULT_SCALE_CHROMA_PATH)
    parser.add_argument("--chroma-collection", type=str, default=DEFAULT_SCALE_CHROMA_COLLECTION)
    parser.add_argument(
        "--include-demo",
        action="store_true",
        help="把原 teller_kb.json 6 条一并并入 scale KB（便于旧问题仍可问）",
    )
    parser.add_argument(
        "--vectors-only",
        action="store_true",
        help="跳过 PDF ingest，仅基于已有 scale chunks 重建向量",
    )
    parser.add_argument(
        "--skip-chunks",
        action="store_true",
        help="只做 PDF→KB，不切 chunk",
    )
    parser.add_argument(
        "--build-vectors",
        action="store_true",
        help="切完 chunk 后构建 JSON/Chroma 向量索引",
    )
    parser.add_argument(
        "--store",
        choices=("json", "chroma", "both"),
        default="both",
        help="向量索引目标（配合 --build-vectors）",
    )
    parser.add_argument(
        "--provider",
        choices=("auto", "openai", "hash"),
        default="hash",
        help="embedding 提供方；默认 hash 可离线（演示可用；质量一般）",
    )
    parser.add_argument("--no-extracted", action="store_true", help="不写 extracted/*.txt")
    args = parser.parse_args()

    if args.vectors_only:
        if not args.scale_chunks.is_file():
            print(f"缺少 chunks 文件: {args.scale_chunks}，请先完整跑一次 ingest")
            return 1
        print(f"Vectors-only from: {args.scale_chunks}")
        _build_vectors(
            chunks_path=args.scale_chunks,
            embeddings_path=args.scale_embeddings,
            chroma_path=args.chroma_path,
            chroma_collection=args.chroma_collection,
            store=args.store,
            provider=args.provider,
        )
        print("Done. 请将 .env 中 RAG_EMBEDDING_PROVIDER 设为 openai（若用 OpenAI/百炼向量），并重启后端。")
        return 0

    t0 = time.perf_counter()
    print(f"Scanning: {args.raw_dir}")
    result = ingest_corpus(
        raw_dir=args.raw_dir,
        manifest_path=args.manifest,
        scale_kb_path=args.scale_kb,
        include_demo_kb=args.include_demo,
        write_extracted=not args.no_extracted,
    )
    elapsed = (time.perf_counter() - t0) * 1000
    print(
        f"Ingest OK: {result['ok']} docs "
        f"(failed={result['failed']}) by_category={result['by_category']} "
        f"in {elapsed:.0f}ms"
    )
    print(f"  KB:       {result['scale_kb_path']}")
    print(f"  Manifest: {result['manifest_path']}")

    if args.skip_chunks:
        return 0

    chunks = build_and_save_chunks(args.scale_kb, args.scale_chunks)
    print(f"Chunks: {len(chunks)} -> {args.scale_chunks}")

    if args.build_vectors:
        _build_vectors(
            chunks_path=args.scale_chunks,
            embeddings_path=args.scale_embeddings,
            chroma_path=args.chroma_path,
            chroma_collection=args.chroma_collection,
            store=args.store,
            provider=args.provider,
        )

    print("\nNext: 在 backend/.env 中启用 scale 索引，例如：")
    print("  RAG_BACKEND=hybrid")
    print(f"  RAG_CHUNK_PATH={args.scale_chunks.as_posix()}")
    print(f"  RAG_EMBEDDINGS_PATH={args.scale_embeddings.as_posix()}")
    print("  RAG_VECTOR_STORE=json")
    print("  # 或 Chroma：")
    print("  # RAG_VECTOR_STORE=chroma")
    print(f"  # RAG_CHROMA_PATH={args.chroma_path.as_posix()}")
    print(f"  # RAG_CHROMA_COLLECTION={args.chroma_collection}")
    print("然后重启后端，用 teller 账号提问文档中的真实表述。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
