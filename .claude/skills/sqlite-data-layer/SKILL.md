---
name: sqlite-data-layer
description: Use when changing schema or queries.
---
# SQLite data layer

- Schema in `medifact/db/schema.sql`; `PRAGMA foreign_keys=ON`; WAL. Every table: `id INTEGER PRIMARY KEY`,
  `created_at`, and `user_id` FK (`ON DELETE CASCADE`) except `users`/`llm_calls`.
- Migrations: `medifact/db/migrations.py` — `schema_version` table; append new numbered steps, never edit old ones.
- Repository template:
```python
def list_medicines(conn, user_id: int, active_only=True) -> list[dict]:
    sql = "SELECT * FROM medicines WHERE user_id = ?" + (" AND is_active = 1" if active_only else "")
    return rows(conn.execute(sql, (user_id,)))
```
- **Always** take `user_id` and filter by it; parameterized queries only (no f-string values).
- `_enc` columns: `crypto.encrypt_text()` on write, `crypto.decrypt_text()` on read — inside the repository.
