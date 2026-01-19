"""Clear lecture room locks for non-lab offerings.

Why:
- The CSV seeding previously set `course_offerings.locked_lecture_room_id` based on the CSV "Room"
  column, which over-constrains the solvers.
- Per policy: only laboratory courses should carry locked rooms.

Usage (repo root):
  # Docker DB on host port 3307
  python backend/tools/clear_lecture_room_locks.py --db-port 3307 --year 2025 --semester 1

  # Dry-run
  python backend/tools/clear_lecture_room_locks.py --db-port 3307 --year 2025 --semester 1 --dry-run

This tool is safe to run repeatedly.
"""

from __future__ import annotations

import argparse
import os
import sys


# Allow running from repo root by ensuring `backend/` is on sys.path.
_HERE = os.path.dirname(__file__)
_BACKEND_ROOT = os.path.abspath(os.path.join(_HERE, ".."))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db-host", default=os.getenv("DB_HOST", "localhost"))
    parser.add_argument("--db-port", default=os.getenv("DB_PORT", "3306"))
    parser.add_argument("--db-user", default=os.getenv("DB_USER", "root"))
    parser.add_argument("--db-password", default=os.getenv("DB_PASSWORD", "password"))
    parser.add_argument("--db-name", default=os.getenv("DB_NAME", "scheduling_system"))
    parser.add_argument("--year", type=int, default=2025)
    parser.add_argument("--semester", type=int, choices=[1, 2], default=1)
    parser.add_argument("--dry-run", action="store_true")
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
        q = (
            db.query(models.CourseOffering)
            .join(models.Course, models.CourseOffering.course_id == models.Course.course_id)
            .filter(models.CourseOffering.academic_year == int(args.year))
            .filter(models.CourseOffering.semester == int(args.semester))
            .filter(models.CourseOffering.locked_lecture_room_id.isnot(None))
            # Treat "non-lab" as lab_hours <= 0 (source-of-truth is hours).
            .filter((models.Course.lab_hours.is_(None)) | (models.Course.lab_hours <= 0))
        )

        affected = q.all()
        if not affected:
            print("No lecture room locks to clear for non-lab offerings.")
            return 0

        print(
            f"Found {len(affected)} offering(s) with locked_lecture_room_id set "
            f"for non-lab courses (AY {args.year} Sem {args.semester})."
        )

        if args.dry_run:
            # Print a small sample for verification.
            for o in affected[:20]:
                code = getattr(getattr(o, "course", None), "course_code", None) or f"course_id={o.course_id}"
                print(f"- offering_id={o.offering_id} {code}: locked_lecture_room_id={o.locked_lecture_room_id}")
            if len(affected) > 20:
                print("...")
            print("Dry-run: no changes applied.")
            return 0

        for o in affected:
            o.locked_lecture_room_id = None

        db.commit()
        print(f"Cleared locked_lecture_room_id for {len(affected)} offering(s).")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
