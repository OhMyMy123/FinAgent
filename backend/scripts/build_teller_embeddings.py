#!/usr/bin/env python
"""V4.1.1 — 为 teller chunks 生成向量索引 JSON（OpenAI 或离线 hash）"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.rag.chunker import DEFAULT_CHUNKS_PATH, load_chunks
from app.rag.embedder import get_embedder
from app.rag.vector_store import DEFAULT_EMBEDDINGS_PATH, build_vectors_for_chunks, write_embeddings_file


def main() -> None:
    parser = argparse.ArgumentParser(description="Build teller KB vector embeddings JSON")
    parser.add_argument(
        "--chunks",
        type=Path,
        default=DEFAULT_CHUNKS_PATH,
        help="Chunk JSON path",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_EMBEDDINGS_PATH,
        help="Embeddings JSON output path",
    )
    parser.add_argument(
        "--provider",
        choices=("auto", "openai", "hash"),
        default="auto",
        help="Embedding provider (hash works offline for CI)",
    )
    args = parser.parse_args()

    import app.config as config_mod

    if args.provider != "auto":
        config_mod.settings.rag_embedding_provider = args.provider

    chunks = list(load_chunks(str(args.chunks)))
    prefer_openai = config_mod.settings.rag_embedding_provider_resolved == "openai"
    if args.provider == "openai":
        prefer_openai = True
    elif args.provider == "hash":
        prefer_openai = False

    embedder = get_embedder(prefer_openai=prefer_openai)
    vectors = build_vectors_for_chunks(chunks, embedder)
    out = write_embeddings_file(
        chunks,
        vectors,
        provider=embedder.provider,
        model=embedder.model,
        output_path=args.output,
    )
    print(f"Wrote {len(vectors)} vectors ({embedder.provider}/{embedder.model}) -> {out}")


if __name__ == "__main__":
    main()
