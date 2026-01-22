"""Inspect schedules for a given solver_run_id.

Usage (inside backend container):
  python tools/checks/inspect_solver_run_schedules.py 22
"""

from __future__ import annotations

import os
import sys

from sqlalchemy import asc

# Ensure app is in path (container runs from /app/backend)
sys.path.append(os.getcwd())

from app.database import SessionLocal
from app import models


def main() -> int:
    if len(sys.argv) < 2:
        print("Usage: python tools/checks/inspect_solver_run_schedules.py <solver_run_id>")
        return 2

    run_id = int(sys.argv[1])

    db = SessionLocal()
    try:
        run = db.query(models.SolverRun).filter(models.SolverRun.solver_run_id == run_id).first()
        if not run:
            print(f"No solver run found for solver_run_id={run_id}")
            return 1

        print(f"Run ID: {run.solver_run_id}")
        print(f"Status: {run.status}")
        print(f"Type: {run.solver_type}")
        print(f"Created: {run.created_at}")
        if run.error_message:
            print("--- Error Message (preview) ---")
            print(str(run.error_message)[:1200])
            print("------------------------------")

        rows = (
            db.query(models.GeneratedSchedule)
            .filter(models.GeneratedSchedule.solver_run_id == run_id)
            .order_by(
                asc(models.GeneratedSchedule.day_of_week),
                asc(models.GeneratedSchedule.start_time),
                asc(models.GeneratedSchedule.end_time),
                asc(models.GeneratedSchedule.schedule_id),
            )
            .all()
        )

        print(f"Schedules: {len(rows)}")
        for s in rows:
            off = db.query(models.CourseOffering).filter(models.CourseOffering.offering_id == s.offering_id).first()
            course_code = off.course.course_code if off and off.course else None
            section = off.section_id if off else None
            prof_id = off.professor_id if off else None
            room = db.query(models.Room).filter(models.Room.room_id == s.room_id).first()
            room_code = room.room_code if room else None
            ts = db.query(models.Timeslot).filter(models.Timeslot.timeslot_id == s.timeslot_id).first() if s.timeslot_id else None
            ts_st = ts.start_time if ts else None
            ts_et = ts.end_time if ts else None
            ts_dur = ts.duration_hours if ts else None

            print(
                f"- schedule_id={s.schedule_id} offering_id={s.offering_id} course={course_code} section={section} "
                f"mtype={s.meeting_type} day={s.day_of_week} start={s.start_time} end={s.end_time} "
                f"timeslot_id={s.timeslot_id} ts=({ts_st}-{ts_et}, dur={ts_dur}) room={room_code} prof_id={prof_id}"
            )

        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
