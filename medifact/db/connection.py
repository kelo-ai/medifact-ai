"""SQLite connection helpers: one connection per thread (Streamlit runs each session in its own thread)."""
from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from medifact.config import get_settings


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = Path(db_path or get_settings().db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


_local = threading.local()
_all: list[sqlite3.Connection] = []
_lock = threading.Lock()
_migrated: set[str] = set()


def get_conn() -> sqlite3.Connection:
    """Connection for the current thread, so concurrent sessions never share a transaction."""
    path = get_settings().db_path
    conn = getattr(_local, "conn", None)
    if conn is None or getattr(_local, "path", None) != path:
        conn = connect(path)
        _local.conn, _local.path = conn, path
        with _lock:
            _all.append(conn)
            if str(path) not in _migrated:
                from medifact.db.migrations import migrate

                migrate(conn)
                _migrated.add(str(path))
    return conn


def reset_conn() -> None:
    with _lock:
        for c in _all:
            try:
                c.close()
            except Exception:
                pass
        _all.clear()
        _migrated.clear()
    _local.conn = None
    _local.path = None
