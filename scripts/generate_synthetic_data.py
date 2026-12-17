"""Generate synthetic demo files in demo_data/ and seed the demo patient account.

Usage:  python scripts/generate_synthetic_data.py [--files-only]
All data is synthetic: no real people, clinics or labs.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from medifact.config import DEMO_EMAIL, DEMO_PASSWORD  # noqa: E402
from medifact.db.connection import get_conn  # noqa: E402
from medifact.services.demo_data import generate_files, seed_demo  # noqa: E402


def main() -> None:
    for p in generate_files():
        print(f"wrote {p.relative_to(p.parent.parent)}")
    if "--files-only" in sys.argv:
        return
    uid = seed_demo(get_conn())
    print(f"seeded demo patient (user id {uid}): {DEMO_EMAIL} / {DEMO_PASSWORD}")


if __name__ == "__main__":
    main()
