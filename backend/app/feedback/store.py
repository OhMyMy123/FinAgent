"""V5.5 — 用户反馈存储（👍👎 → SQLite）。"""

from __future__ import annotations

import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

_DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "feedback" / "feedback.db"

_lock = threading.Lock()
_db_path: Optional[Path] = None


def configure_feedback_db(path: Path | str | None) -> None:
    global _db_path
    _db_path = Path(path) if path else _DEFAULT_DB


def get_feedback_db_path() -> Path:
    if _db_path is None:
        configure_feedback_db(None)
    assert _db_path is not None
    return _db_path


def reset_feedback_db(path: Path | str | None = None) -> None:
    configure_feedback_db(path)
    db_path = get_feedback_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        if db_path.exists():
            db_path.unlink()
        _init_db(db_path)


def _connect() -> sqlite3.Connection:
    db_path = get_feedback_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def _init_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS feedback (
                feedback_id TEXT PRIMARY KEY,
                timestamp TEXT NOT NULL,
                session_id TEXT,
                request_id TEXT,
                user_id TEXT,
                username TEXT,
                scene TEXT,
                rating TEXT NOT NULL,
                comment TEXT,
                message_preview TEXT
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_feedback_ts ON feedback(timestamp DESC)"
        )
        conn.commit()
    finally:
        conn.close()


def ensure_feedback_db() -> None:
    _init_db(get_feedback_db_path())


def create_feedback(
    *,
    rating: str,
    session_id: Optional[str] = None,
    request_id: Optional[str] = None,
    user_id: Optional[str] = None,
    username: Optional[str] = None,
    scene: Optional[str] = None,
    comment: Optional[str] = None,
    message_preview: Optional[str] = None,
) -> Dict[str, Any]:
    rating_norm = (rating or "").strip().lower()
    if rating_norm not in ("up", "down", "👍", "👎", "good", "bad"):
        raise ValueError("rating 须为 up/down（或 good/bad）")
    if rating_norm in ("👍", "good"):
        rating_norm = "up"
    if rating_norm in ("👎", "bad"):
        rating_norm = "down"

    ensure_feedback_db()
    feedback_id = str(uuid.uuid4())
    ts = datetime.now(timezone.utc).isoformat()
    row = {
        "feedback_id": feedback_id,
        "timestamp": ts,
        "session_id": session_id,
        "request_id": request_id,
        "user_id": user_id,
        "username": username,
        "scene": scene,
        "rating": rating_norm,
        "comment": (comment or "").strip()[:500] or None,
        "message_preview": (message_preview or "").strip()[:200] or None,
    }
    with _lock:
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT INTO feedback (
                    feedback_id, timestamp, session_id, request_id, user_id, username,
                    scene, rating, comment, message_preview
                ) VALUES (
                    :feedback_id, :timestamp, :session_id, :request_id, :user_id, :username,
                    :scene, :rating, :comment, :message_preview
                )
                """,
                row,
            )
            conn.commit()
        finally:
            conn.close()
    return row


def list_feedback(
    *,
    rating: Optional[str] = None,
    session_id: Optional[str] = None,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    ensure_feedback_db()
    limit = max(1, min(int(limit), 200))
    clauses: List[str] = []
    params: Dict[str, Any] = {"limit": limit}
    if rating:
        clauses.append("rating = :rating")
        params["rating"] = rating
    if session_id:
        clauses.append("session_id = :session_id")
        params["session_id"] = session_id
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT * FROM feedback {where} ORDER BY timestamp DESC LIMIT :limit"
    with _lock:
        conn = _connect()
        try:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()
