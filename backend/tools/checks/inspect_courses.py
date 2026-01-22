"""Inspect course hour/unit fields for one or more course codes.

Usage (inside backend container):
  python tools/checks/inspect_courses.py QECA010 QECA312
"""

from __future__ import annotations

import os
import sys

# Ensure app is in path
sys.path.append(os.getcwd())

from app.database import SessionLocal
from app import models


def main() -> int:
    codes = [c.strip().upper() for c in sys.argv[1:] if c.strip()]
    if not codes:
        print("Usage: python tools/checks/inspect_courses.py <COURSE_CODE> [COURSE_CODE ...]")
        return 2

    db = SessionLocal()
    try:
        rows = db.query(models.Course).filter(models.Course.course_code.in_(codes)).order_by(models.Course.course_code, models.Course.course_id).all()
        print(f"Requested: {codes}")
        print(f"Found: {len(rows)} course row(s)")
        for c in rows:
            print(
                f"- course_id={c.course_id} code={c.course_code} name={getattr(c, 'course_name', None)!r} "
                f"units={getattr(c, 'units', None)} pay_units={getattr(c, 'pay_units', None)} "
                f"lecture_hours={getattr(c, 'lecture_hours', None)} lab_hours={getattr(c, 'lab_hours', None)} "
                f"year_level={getattr(c, 'year_level', None)}"
            )
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
