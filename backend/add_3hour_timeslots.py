"""Add 3-hour (3.0h) timeslots for paired-day 4-unit courses.

This inserts (upserts) three 3-hour timeslots per day (Monday–Saturday):
- a morning block
- an afternoon block
- an evening block

It is intentionally conservative to avoid exploding the candidate space.

Usage:
  python add_3hour_timeslots.py

Optional env overrides:
    TIMESLOT_3H_MORNING_START=08:00
    TIMESLOT_3H_AFTERNOON_START=13:30
    TIMESLOT_3H_EVENING_START=18:00

Notes:
- This script inserts exactly these start times by default.
- It is safe to run multiple times (upsert by (day, start, end)).
"""

from __future__ import annotations

from datetime import time
import os

from app.database import SessionLocal
from app import models


def _parse_hhmm(value: str) -> time | None:
    s = (value or "").strip()
    if not s:
        return None
    try:
        hh, mm = s.split(":", 1)
        return time(int(hh), int(mm))
    except Exception:
        return None


def _add_minutes(start: time, minutes: int) -> time | None:
    total = int(start.hour) * 60 + int(start.minute) + int(minutes)
    if total >= 24 * 60:
        return None
    return time(total // 60, total % 60)


def _upsert_timeslot(db, *, day: str, start: time, end: time, duration_hours: float) -> bool:
    existing = (
        db.query(models.Timeslot)
        .filter(
            models.Timeslot.day_of_week == day,
            models.Timeslot.start_time == start,
            models.Timeslot.end_time == end,
        )
        .one_or_none()
    )
    if existing is None:
        db.add(
            models.Timeslot(
                day_of_week=day,
                start_time=start,
                end_time=end,
                duration_hours=float(duration_hours),
                is_blocked=False,
            )
        )
        return True

    # Keep user-managed fields (is_blocked/notes) intact.
    changed = False
    try:
        if float(existing.duration_hours) != float(duration_hours):
            existing.duration_hours = float(duration_hours)
            changed = True
    except Exception:
        existing.duration_hours = float(duration_hours)
        changed = True
    return changed


def main() -> int:
    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]

    # Default to your requested grid.
    env_morning = _parse_hhmm(os.getenv("TIMESLOT_3H_MORNING_START", "08:00"))
    env_afternoon = _parse_hhmm(os.getenv("TIMESLOT_3H_AFTERNOON_START", "13:30"))
    env_evening = _parse_hhmm(os.getenv("TIMESLOT_3H_EVENING_START", "18:00"))

    starts = [t for t in [env_morning, env_afternoon, env_evening] if t is not None]
    if not starts:
        starts = [time(8, 0), time(13, 30), time(18, 0)]

    db = SessionLocal()
    try:
        changed_count = 0

        for day in days:
            for start in starts:
                end = _add_minutes(start, 180)
                if end is None:
                    continue
                changed = _upsert_timeslot(db, day=day, start=start, end=end, duration_hours=3.0)
                if changed:
                    changed_count += 1

        db.commit()
        print(
            "Done. Ensured 3-hour timeslots exist for Monday–Saturday "
            f"at starts: {', '.join(s.strftime('%H:%M') for s in starts)}. "
            f"Rows added/updated: {int(changed_count)}"
        )
        return 0
    finally:
        try:
            db.close()
        except Exception:
            pass


if __name__ == "__main__":
    raise SystemExit(main())
