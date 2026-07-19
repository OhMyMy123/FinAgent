"""V5.6 — 语义缓存。"""

from app.cache.semantic_cache import (
    cache_stats,
    clear_semantic_cache,
    lookup_semantic_cache,
    store_semantic_cache,
)

__all__ = [
    "cache_stats",
    "clear_semantic_cache",
    "lookup_semantic_cache",
    "store_semantic_cache",
]
