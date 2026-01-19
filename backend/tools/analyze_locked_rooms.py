"""Analyze how many offerings are locked to each room.

Usage (from repo root):
  DB_PORT=3307 python backend/tools/analyze_locked_rooms.py --year 2025 --semester 1

This helps diagnose LP/ASP infeasibility driven by excessive room locking.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import Counter


# Allow running from repo root by ensuring `backend/` is on sys.path.
_HERE = os.path.dirname(__file__)
_BACKEND_ROOT = os.path.abspath(os.path.join(_HERE, ".."))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)


def _room_code(db, models, room_id: int | None) -> str | None:
    if not room_id:
        return None
    r = db.get(models.Room, room_id)
    return r.room_code if r else f"id:{room_id}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db-host", default=os.getenv("DB_HOST", "localhost"))
    parser.add_argument("--db-port", default=os.getenv("DB_PORT", "3306"))
    parser.add_argument("--db-user", default=os.getenv("DB_USER", "root"))
    parser.add_argument("--db-password", default=os.getenv("DB_PASSWORD", "password"))
    parser.add_argument("--db-name", default=os.getenv("DB_NAME", "scheduling_system"))
    parser.add_argument("--year", type=int, default=2025)
    parser.add_argument("--semester", type=int, default=1)
    parser.add_argument("--top", type=int, default=20)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()

    # Ensure DB settings are applied before importing app.database.
    os.environ["DB_HOST"] = str(args.db_host)
    os.environ["DB_PORT"] = str(args.db_port)
    os.environ["DB_USER"] = str(args.db_user)
    os.environ["DB_PASSWORD"] = str(args.db_password)
    os.environ["DB_NAME"] = str(args.db_name)

    from app.database import SessionLocal  # noqa: E402
    from app import models  # noqa: E402

    db = SessionLocal()
    try:
        offs = (
            db.query(models.CourseOffering)
            .filter(
                models.CourseOffering.academic_year == args.year,
                models.CourseOffering.semester == args.semester,
            )
            .all()
        )

        lec = Counter()
        lab = Counter()
        for o in offs:
            lec_code = _room_code(db, models, o.locked_lecture_room_id)
            lab_code = _room_code(db, models, o.locked_lab_room_id)
            if lec_code:
                lec[lec_code] += 1
            if lab_code:
                lab[lab_code] += 1

        lines: list[str] = []
        lines.append(f"Locked room usage for AY {args.year} Sem {args.semester}:")
        lines.append(f"  Offerings: {len(offs)}")
        lines.append(f"  Offerings with locked lecture room: {sum(1 for o in offs if o.locked_lecture_room_id)}")
        lines.append(f"  Offerings with locked lab room: {sum(1 for o in offs if o.locked_lab_room_id)}")
        lines.append(f"  Unique locked lecture rooms: {len(lec)}")
        lines.append(f"  Unique locked lab rooms: {len(lab)}")
        lines.append("")
        lines.append("Top locked lecture rooms:")
        for k, v in lec.most_common(args.top):
            lines.append(f"  {k}: {v}")
        lines.append("")
        lines.append("Top locked lab rooms:")
        for k, v in lab.most_common(args.top):
            lines.append(f"  {k}: {v}")

        report = "\n".join(lines) + "\n"
        print(report, end="")

        if args.out:
            os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(report)

        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
