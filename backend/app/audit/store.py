"""V4.4 — SQLite 审计事件存储"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

_DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "audit" / "events.db"

_lock = threading.Lock()
_db_path: Optional[Path] = None


def configure_audit_db(path: Path | str | None) -> None:
    global _db_path
    _db_path = Path(path) if path else _DEFAULT_DB


def get_audit_db_path() -> Path:
    if _db_path is None:
        configure_audit_db(None)
    assert _db_path is not None
    return _db_path


def reset_audit_db(path: Path | str | None = None) -> None:
    """测试用：重置 DB 路径并清空表。"""
    configure_audit_db(path)
    db_path = get_audit_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        if db_path.exists():
            db_path.unlink()
        _init_db(db_path)


def _connect() -> sqlite3.Connection:
    db_path = get_audit_db_path()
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
            CREATE TABLE IF NOT EXISTS audit_events (
                event_id TEXT PRIMARY KEY,
                timestamp TEXT NOT NULL,
                event_type TEXT NOT NULL,
                outcome TEXT NOT NULL,
                request_id TEXT,
                user_id TEXT,
                username TEXT,
                role TEXT,
                session_id TEXT,
                scene TEXT,
                resolved_scene TEXT,
                tool_name TEXT,
                message_preview TEXT,
                detail_json TEXT
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_events(timestamp DESC)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_audit_request ON audit_events(request_id)"
        )
        conn.commit()
    finally:
        conn.close()


def append_event(event: Dict[str, Any]) -> None:
    with _lock:
        db_path = get_audit_db_path()
        if not db_path.exists():
            _init_db(db_path)
        conn = _connect()
        try:
            conn.execute(
                """
                INSERT INTO audit_events (
                    event_id, timestamp, event_type, outcome, request_id,
                    user_id, username, role, session_id, scene, resolved_scene,
                    tool_name, message_preview, detail_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event["event_id"],
                    event["timestamp"],
                    event["event_type"],
                    event["outcome"],
                    event.get("request_id"),
                    event.get("user_id"),
                    event.get("username"),
                    event.get("role"),
                    event.get("session_id"),
                    event.get("scene"),
                    event.get("resolved_scene"),
                    event.get("tool_name"),
                    event.get("message_preview"),
                    json.dumps(event.get("detail") or {}, ensure_ascii=False),
                ),
            )
            conn.commit()
        finally:
            conn.close()


def query_events(
    *,
    user_id: Optional[str] = None,
    session_id: Optional[str] = None,
    request_id: Optional[str] = None,
    event_type: Optional[str] = None,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    with _lock:
        db_path = get_audit_db_path()
        if not db_path.exists():
            return []
        conn = _connect()
        try:
            clauses: List[str] = []
            params: List[Any] = []
            if user_id:
                clauses.append("user_id = ?")
                params.append(user_id)
            if session_id:
                clauses.append("session_id = ?")
                params.append(session_id)
            if request_id:
                clauses.append("request_id = ?")
                params.append(request_id)
            if event_type:
                clauses.append("event_type = ?")
                params.append(event_type)
            where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            params.append(max(1, min(limit, 200)))
            rows = conn.execute(
                f"""
                SELECT * FROM audit_events
                {where}
                ORDER BY timestamp DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
            results: List[Dict[str, Any]] = []
            for row in rows:
                detail = {}
                if row["detail_json"]:
                    try:
                        detail = json.loads(row["detail_json"])
                    except json.JSONDecodeError:
                        detail = {}
                results.append(
                    {
                        "event_id": row["event_id"],
                        "timestamp": row["timestamp"],
                        "event_type": row["event_type"],
                        "outcome": row["outcome"],
                        "request_id": row["request_id"],
                        "user_id": row["user_id"],
                        "username": row["username"],
                        "role": row["role"],
                        "session_id": row["session_id"],
                        "scene": row["scene"],
                        "resolved_scene": row["resolved_scene"],
                        "tool_name": row["tool_name"],
                        "message_preview": row["message_preview"],
                        "detail": detail,
                    }
                )
            return results
        finally:
            conn.close()
