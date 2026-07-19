"""V5.7 — LLM 调用并发槽位（Semaphore）。"""

from __future__ import annotations

import asyncio
import logging
import threading
from contextlib import contextmanager
from typing import Any, Dict, Iterator, Optional

import app.config as config_mod

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_sem: Optional[threading.BoundedSemaphore] = None
_sem_limit: int = 0
_acquire_count = 0
_wait_count = 0
_reject_count = 0
_in_flight = 0


class LlmSemaphoreTimeout(TimeoutError):
    """等待 LLM 槽位超时。"""


def _desired_limit() -> int:
    return max(1, int(config_mod.settings.llm_semaphore_limit))


def reset_llm_semaphore() -> None:
    """按当前 Settings 重建 Semaphore（测试 / 配置热更新后调用）。"""
    global _sem, _sem_limit, _acquire_count, _wait_count, _reject_count, _in_flight
    with _lock:
        _sem_limit = _desired_limit()
        _sem = threading.BoundedSemaphore(_sem_limit)
        _acquire_count = 0
        _wait_count = 0
        _reject_count = 0
        _in_flight = 0


def _ensure_sem() -> threading.BoundedSemaphore:
    global _sem, _sem_limit
    with _lock:
        limit = _desired_limit()
        if _sem is None or _sem_limit != limit:
            _sem_limit = limit
            _sem = threading.BoundedSemaphore(limit)
        return _sem


def llm_semaphore_stats() -> Dict[str, Any]:
    with _lock:
        return {
            "enabled": bool(config_mod.settings.llm_semaphore_enabled),
            "limit": _sem_limit or _desired_limit(),
            "in_flight": _in_flight,
            "acquire_count": _acquire_count,
            "wait_count": _wait_count,
            "reject_count": _reject_count,
        }


def llm_semaphore_health_payload() -> Dict[str, Any]:
    snap = llm_semaphore_stats()
    return {
        "llm_semaphore_enabled": snap["enabled"],
        "llm_semaphore_limit": int(snap["limit"]),
        "llm_semaphore_in_flight": int(snap["in_flight"]),
        "llm_semaphore_acquire_count": int(snap["acquire_count"]),
        "llm_semaphore_wait_count": int(snap["wait_count"]),
        "llm_semaphore_reject_count": int(snap["reject_count"]),
    }


def _timeout_seconds() -> Optional[float]:
    raw = float(config_mod.settings.llm_semaphore_timeout_seconds)
    if raw <= 0:
        return None
    return raw


@contextmanager
def acquire_llm_slot() -> Iterator[None]:
    """同步占用一个 LLM 槽位；关闭时 no-op。"""
    global _acquire_count, _wait_count, _reject_count, _in_flight

    if not config_mod.settings.llm_semaphore_enabled:
        yield
        return

    sem = _ensure_sem()
    timeout = _timeout_seconds()
    with _lock:
        _wait_count += 1
    try:
        if timeout is None:
            acquired = sem.acquire(blocking=True)
        else:
            acquired = sem.acquire(blocking=True, timeout=timeout)
    except Exception:  # noqa: BLE001
        with _lock:
            _reject_count += 1
        raise

    if not acquired:
        with _lock:
            _reject_count += 1
        raise LlmSemaphoreTimeout(
            f"LLM semaphore timeout after {timeout}s (limit={_sem_limit})"
        )

    with _lock:
        _acquire_count += 1
        _in_flight += 1
    try:
        yield
    finally:
        with _lock:
            _in_flight = max(0, _in_flight - 1)
        sem.release()


async def acquire_llm_slot_async() -> None:
    """异步路径：在线程中阻塞获取槽位，避免长时间占满 event loop 自旋。"""
    if not config_mod.settings.llm_semaphore_enabled:
        return
    await asyncio.to_thread(_blocking_acquire)


def _blocking_acquire() -> None:
    global _acquire_count, _wait_count, _reject_count, _in_flight

    sem = _ensure_sem()
    timeout = _timeout_seconds()
    with _lock:
        _wait_count += 1
    if timeout is None:
        acquired = sem.acquire(blocking=True)
    else:
        acquired = sem.acquire(blocking=True, timeout=timeout)
    if not acquired:
        with _lock:
            _reject_count += 1
        raise LlmSemaphoreTimeout(
            f"LLM semaphore timeout after {timeout}s (limit={_sem_limit})"
        )
    with _lock:
        _acquire_count += 1
        _in_flight += 1


def release_llm_slot() -> None:
    global _in_flight
    if not config_mod.settings.llm_semaphore_enabled:
        return
    sem = _ensure_sem()
    with _lock:
        _in_flight = max(0, _in_flight - 1)
    try:
        sem.release()
    except ValueError:
        # BoundedSemaphore 过量 release
        logger.warning("LLM semaphore release ignored (already at limit)")


def apply_llm_concurrency_limit(llm: Any) -> Any:
    """
    包装 ChatOpenAI：在 _generate / _agenerate 入口占用 Semaphore。
    覆盖 sync invoke 与 async astream/ainvoke 主路径。
    """
    if getattr(llm, "_finagent_llm_limited", False):
        return llm
    if not hasattr(llm, "_generate"):
        return llm

    orig_generate = llm._generate
    orig_agenerate = getattr(llm, "_agenerate", None)

    def _generate(*args: Any, **kwargs: Any) -> Any:
        with acquire_llm_slot():
            return orig_generate(*args, **kwargs)

    llm._generate = _generate  # type: ignore[method-assign]

    if callable(orig_agenerate):

        async def _agenerate(*args: Any, **kwargs: Any) -> Any:
            await acquire_llm_slot_async()
            try:
                return await orig_agenerate(*args, **kwargs)
            finally:
                release_llm_slot()

        llm._agenerate = _agenerate  # type: ignore[method-assign]

    llm._finagent_llm_limited = True  # type: ignore[attr-defined]
    return llm
