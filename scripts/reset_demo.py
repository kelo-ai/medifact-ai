"""Wipe and regenerate the demo account (demo@medifact.pk)."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from medifact.db.connection import get_conn  # noqa: E402
from medifact.services.demo_data import delete_demo_user, seed_demo  # noqa: E402

if __name__ == "__main__":
    conn = get_conn()
    delete_demo_user(conn)
    uid = seed_demo(conn)
    print(f"Demo account reset (user id {uid}).")
