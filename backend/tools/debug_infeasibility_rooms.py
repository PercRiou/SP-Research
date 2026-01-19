"""Debug solver infeasibility related to room candidates.

Prints offering locks + room flags for selected course codes.

Usage (repo root):
  $env:DB_HOST='localhost'; $env:DB_PORT='3307'
  python backend/tools/debug_infeasibility_rooms.py --year 2025 --semester 1 --codes QCPA212 QCPP412 QCCP220

"""

from __future__ import annotations

import argparse
import os
import sys

_HERE = os.path.dirname(__file__)
_BACKEND_ROOT = os.path.abspath(os.path.join(_HERE, ".."))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from app.database import SessionLocal
from app import models


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--year", type=int, default=2025)
    p.add_argument("--semester", type=int, default=1)
    p.add_argument("--codes", nargs="*", default=["QCPA212", "QCPP412", "QCCP220"])
    args = p.parse_args()

    with SessionLocal() as db:
        lab_rooms = (
            db.query(models.Room)
            .filter(models.Room.is_lab == True)  # noqa: E712
            .order_by(models.Room.room_code)
            .all()
        )
        print(f"Lab rooms (is_lab=1): {len(lab_rooms)}")
        print("  " + ", ".join(r.room_code for r in lab_rooms[:50]))
        if len(lab_rooms) > 50:
            print("  ...")

        rows = (
            db.query(models.CourseOffering)
            .join(models.Course, models.CourseOffering.course_id == models.Course.course_id)
            .filter(
                models.CourseOffering.academic_year == int(args.year),
                models.CourseOffering.semester == int(args.semester),
            )
            .filter(models.Course.course_code.in_([str(c) for c in args.codes]))
            .order_by(models.Course.course_code, models.CourseOffering.offering_id)
            .all()
        )

        print(f"\nOfferings matched: {len(rows)}")
        for off in rows:
            c = off.course
            lab_room = db.get(models.Room, off.locked_lab_room_id) if off.locked_lab_room_id else None
            lec_room = db.get(models.Room, off.locked_lecture_room_id) if off.locked_lecture_room_id else None

            print("\n---")
            print(f"offering_id={off.offering_id} dept={off.department_id} section={off.section_id}")
            print(f"course={c.course_code} {c.course_name}")
            print(f"course.is_lab={bool(c.is_lab)} lecture_hours={c.lecture_hours} lab_hours={c.lab_hours}")
            print(
                "locked_lab_room_id="
                + str(off.locked_lab_room_id)
                + " room_code="
                + (lab_room.room_code if lab_room else "None")
                + " room.is_lab="
                + (str(bool(lab_room.is_lab)) if lab_room else "None")
            )
            print(
                "locked_lecture_room_id="
                + str(off.locked_lecture_room_id)
                + " room_code="
                + (lec_room.room_code if lec_room else "None")
                + " room.is_lab="
                + (str(bool(lec_room.is_lab)) if lec_room else "None")
            )

            # Show CourseRoom restrictions if any
            cr_rows = (
                db.query(models.CourseRoom)
                .filter(models.CourseRoom.course_id == int(off.course_id))
                .order_by(models.CourseRoom.meeting_type, models.CourseRoom.room_id)
                .all()
            )
            if cr_rows:
                by_type: dict[str, list[str]] = {}
                for cr in cr_rows:
                    room = db.get(models.Room, int(cr.room_id))
                    by_type.setdefault(str(cr.meeting_type), []).append(
                        f"{room.room_code if room else cr.room_id}({'P' if cr.is_preferred else 'A'})"
                    )
                print("CourseRoom policy:")
                for k in sorted(by_type.keys()):
                    print(f"  {k}: {', '.join(by_type[k])}")
            else:
                print("CourseRoom policy: (none)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
