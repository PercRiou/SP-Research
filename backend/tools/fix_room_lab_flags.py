"""Fix room.is_lab flags based on actual usage.

Problem fixed:
- Rooms seeded from CSV may be created first from lecture rows (Lab=No) as is_lab=False.
- Later lab rows reuse the same room_code, but the existing room isn't upgraded to is_lab=True.
- This causes LP/ASP to report "No compatible rooms" for lab meetings.

This script upgrades rooms to lab rooms if:
- room_code contains 'LAB' (heuristic), OR
- the room is referenced by any course_offerings.locked_lab_room_id.

Usage (repo root):
  python backend/tools/fix_room_lab_flags.py

DB connection uses the same env vars as the backend.
"""

from __future__ import annotations

import sys
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def main() -> int:
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.database import engine
    from app import models

    updated = 0
    with Session(engine) as db:
        # Rooms locked for lab offerings must be treated as lab rooms.
        locked_lab_room_ids = {
            int(rid)
            for (rid,) in db.execute(
                select(models.CourseOffering.locked_lab_room_id).where(models.CourseOffering.locked_lab_room_id.isnot(None))
            ).all()
            if rid is not None
        }

        rooms = db.query(models.Room).all()
        for room in rooms:
            code = str(getattr(room, "room_code", "") or "")
            code_u = code.upper()
            should_be_lab = ("LAB" in code_u) or (int(room.room_id) in locked_lab_room_ids)
            if should_be_lab and not bool(getattr(room, "is_lab", False)):
                room.is_lab = True
                updated += 1

        if updated:
            db.commit()

    print(f"OK: upgraded {updated} room(s) to is_lab=True")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
