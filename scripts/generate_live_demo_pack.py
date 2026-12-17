"""Create demo_data/live_demo/: fresh synthetic documents to upload during a live demo.

    python scripts/generate_live_demo_pack.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from medifact.services.live_demo_pack import LIVE_DEMO_FILES, generate_live_demo_pack  # noqa: E402

if __name__ == "__main__":
    for p in generate_live_demo_pack():
        page, shows, _ = LIVE_DEMO_FILES[p.name]
        print(f"{p.name:40s} → {page:16s} {shows}")
