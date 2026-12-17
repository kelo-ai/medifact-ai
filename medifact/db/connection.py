"""SQLite connection helpers."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from medifact.config import get_settings


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = Path(db_path or get_settings().db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


_conn: sqlite3.Connection | None = None
_conn_path: Path | None = None


def get_conn() -> sqlite3.Connection:
    """Process-wide connection, migrated on first use."""
    global _conn, _conn_path
    path = get_settings().db_path
    if _conn is None or _conn_path != path:
        from medifact.db.migrations import migrate

        _conn = connect(path)
        _conn_path = path
        migrate(_conn)
    return _conn


def reset_conn() -> None:
    global _conn, _conn_path
    if _conn is not None:
        _conn.close()
    _conn, _conn_path = None, None
