#!/usr/bin/env python
"""V4.1.0 — 从 teller_kb.json 生成 teller_kb_chunks.json"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.rag.chunker import build_and_save_chunks, DEFAULT_CHUNKS_PATH, DEFAULT_KB_PATH


def main() -> None:
    chunks = build_and_save_chunks(DEFAULT_KB_PATH, DEFAULT_CHUNKS_PATH)
    print(f"Wrote {len(chunks)} chunks -> {DEFAULT_CHUNKS_PATH}")


if __name__ == "__main__":
    main()
