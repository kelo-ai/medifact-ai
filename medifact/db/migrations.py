"""Schema creation and versioned migrations."""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")

# Append-only list of (version, sql) steps applied after the base schema.
MIGRATIONS: list[tuple[int, str]] = [
    (1, ""),  # base schema
]


def migrate(conn: sqlite3.Connection) -> int:
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
    row = conn.execute("SELECT MAX(version) FROM schema_version").fetchone()
    current = row[0] or 0
    for version, sql in MIGRATIONS:
        if version > current:
            if sql:
                conn.executescript(sql)
            conn.execute("INSERT INTO schema_version(version) VALUES (?)", (version,))
            current = version
    conn.commit()
    return current
