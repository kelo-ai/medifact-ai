"""Audit logging (login, upload, verify, delete, export)."""
from __future__ import annotations

import sqlite3


def log(conn: sqlite3.Connection, user_id: int | None, action: str, target: str = "") -> None:
    conn.execute("INSERT INTO audit_log(user_id, action, target) VALUES (?,?,?)", (user_id, action, target[:200]))
    conn.commit()


def list_for_user(conn: sqlite3.Connection, user_id: int, limit: int = 100) -> list[dict]:
    cur = conn.execute(
        "SELECT action, target, created_at FROM audit_log WHERE user_id = ? ORDER BY id DESC LIMIT ?",
        (user_id, limit),
    )
    return [dict(r) for r in cur.fetchall()]
