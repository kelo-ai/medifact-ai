"""SQLite connection helpers.

Streamlit executes every script run in a fresh thread, so the app wraps each run in `run_scope()`: the run gets its
own connection, and when the run ends — normally, by error, or interrupted by a rerun/stop (BaseException) — any
unfinished transaction is rolled back and the connection closed. Without this, an interrupted write kept the
write lock forever and every later write failed with "database is locked".
"""
from __future__ import annotations

import contextlib
from collections.abc import Iterator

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


def release_conn() -> None:
    """Roll back anything unfinished on this thread's connection and close it."""
    conn = getattr(_local, "conn", None)
    _local.conn = None
    _local.path = None
    if conn is None:
        return
    try:
        if conn.in_transaction:
            conn.rollback()
    except Exception:
        pass
    try:
        conn.close()
    except Exception:
        pass
    with _lock:
        if conn in _all:
            _all.remove(conn)


@contextlib.contextmanager
def run_scope() -> Iterator[None]:
    """Wrap one Streamlit script run. Releases the connection even on rerun/stop (BaseException)."""
    try:
        yield
    finally:
        release_conn()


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
