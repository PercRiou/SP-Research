"""Apply a coarse CourseTimeslot policy to reduce ASP/LP search space.

Why this exists
If a course has *no* rows in `course_timeslots` for a meeting type, both solvers treat it
as unconstrained and allow *all* available timeslots. For realistic terms, this can
explode the ASP (clingo) search space and make runs slow.

This script adds *allowed* (not required) timeslots for courses in a given term.
It does **not** touch solver code.

Usage (dry-run):
    python apply_course_timeslots_policy.py --academic-year 2025 --semester 1

Apply (writes to DB):
    python apply_course_timeslots_policy.py --academic-year 2025 --semester 1 --apply

If your DB is in docker-compose (port 3307 on host), run from repo root:
    $env:DB_HOST='localhost'; $env:DB_PORT='3307'; $env:DB_USER='root'; $env:DB_PASSWORD='password'; $env:DB_NAME='scheduling_system'
    cd backend
    ../.venv/Scripts/python.exe ./apply_course_timeslots_policy.py --academic-year 2025 --semester 1 --apply
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import datetime, timezone, time as dt_time
from pathlib import Path

from app.database import SessionLocal
from app import models


DAYS_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")


@dataclass(frozen=True)
class Policy:
    name: str
    lecture_start_min: dt_time | None
    lecture_start_max: dt_time | None
    lab_start_min: dt_time | None
    lab_start_max: dt_time | None


POLICIES: dict[str, Policy] = {
    # Moderate pruning: keeps mornings for lectures and afternoons for labs.
    "moderate": Policy(
        name="moderate",
        lecture_start_min=dt_time(7, 30),
        lecture_start_max=dt_time(12, 0),
        lab_start_min=dt_time(12, 0),
        lab_start_max=dt_time(18, 0),
    ),
    # Middle-ground: fewer lecture slots than moderate, but not as tight as aggressive.
    "balanced": Policy(
        name="balanced",
        lecture_start_min=dt_time(9, 0),
        lecture_start_max=dt_time(12, 0),
        lab_start_min=dt_time(13, 30),
        lab_start_max=dt_time(18, 0),
    ),
    # Aggressive pruning: much narrower windows.
    "aggressive": Policy(
        name="aggressive",
        lecture_start_min=dt_time(9, 0),
        lecture_start_max=dt_time(10, 30),
        lab_start_min=dt_time(13, 30),
        lab_start_max=dt_time(16, 30),
    ),
}


def _parse_hhmm(value: str) -> dt_time:
    parts = value.strip().split(":")
    if len(parts) != 2:
        raise argparse.ArgumentTypeError("Expected HH:MM")
    hh = int(parts[0])
    mm = int(parts[1])
    return dt_time(hh, mm)


def _in_range(t: dt_time, *, lo: dt_time | None, hi: dt_time | None) -> bool:
    if lo is not None and t < lo:
        return False
    if hi is not None and t > hi:
        return False
    return True


def _select_allowed_timeslots(
    timeslots: list[models.Timeslot],
    *,
    meeting_type: str,
    policy: Policy,
    days: tuple[str, ...],
) -> list[models.Timeslot]:
    if meeting_type == "lecture":
        lo, hi = policy.lecture_start_min, policy.lecture_start_max
    elif meeting_type == "lab":
        lo, hi = policy.lab_start_min, policy.lab_start_max
    else:
        # Keep other meeting types unconstrained.
        return []

    filtered = [
        ts
        for ts in timeslots
        if str(ts.day_of_week) in days and _in_range(ts.start_time, lo=lo, hi=hi)
    ]

    # Important: do NOT over-prune lab timeslots here.
    # The ASP solver can require *two* consecutive slots for some labs and will only
    # generate `cand_lab2_time(O,T1,T2)` when both T1 and T2 are feasible.
    # If we remove “end-of-range” timeslots from the allowed set, we can accidentally
    # remove valid second slots (T2) and make the whole instance UNSAT.
    return sorted(filtered, key=lambda t: (str(t.day_of_week), t.start_time, t.end_time, t.timeslot_id))


def main() -> int:
    parser = argparse.ArgumentParser(description="Add CourseTimeslot rows to reduce solver search space.")
    parser.add_argument("--academic-year", type=int, required=True)
    parser.add_argument("--semester", type=int, required=True)
    parser.add_argument(
        "--policy",
        choices=sorted(POLICIES.keys()),
        default="moderate",
        help="Timeslot window policy to apply (default: moderate).",
    )
    parser.add_argument(
        "--days",
        nargs="+",
        default=list(DAYS_WEEKDAYS),
        help="Days of week to include (default: Monday-Friday).",
    )
    parser.add_argument(
        "--mode",
        choices=["fill-missing", "overwrite"],
        default="fill-missing",
        help="fill-missing only adds when a course has zero rows for that meeting_type; overwrite replaces existing rows for those courses/meeting_types.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually write changes to DB. Without this flag, runs as dry-run.",
    )
    args = parser.parse_args()

    policy = POLICIES[args.policy]
    days = tuple(args.days)

    db = SessionLocal()
    try:
        offerings = (
            db.query(models.CourseOffering)
            .filter(
                models.CourseOffering.academic_year == int(args.academic_year),
                models.CourseOffering.semester == int(args.semester),
            )
            .all()
        )
        if not offerings:
            print("No course_offerings found for that term; nothing to do.")
            return 2

        course_ids = sorted({int(o.course_id) for o in offerings})

        available_timeslots = (
            db.query(models.Timeslot)
            .filter(models.Timeslot.is_blocked == False)  # noqa: E712
            .all()
        )
        if not available_timeslots:
            print("No available timeslots (timeslots.is_blocked=0); aborting.")
            return 2

        lecture_ts = _select_allowed_timeslots(available_timeslots, meeting_type="lecture", policy=policy, days=days)
        lab_ts = _select_allowed_timeslots(available_timeslots, meeting_type="lab", policy=policy, days=days)

        if not lecture_ts or not lab_ts:
            print("Selected 0 allowed timeslots for lecture or lab under this policy; aborting.")
            print(f"policy={policy.name} days={days}")
            print(f"lecture_ts={len(lecture_ts)} lab_ts={len(lab_ts)}")
            return 2

        # Determine which courses have which meeting types.
        course_by_id = {c.course_id: c for c in db.query(models.Course).filter(models.Course.course_id.in_(course_ids)).all()}
        course_meeting_types: dict[int, set[str]] = {}
        for cid in course_ids:
            course = course_by_id.get(cid)
            if not course:
                continue
            mt: set[str] = set()
            if int(getattr(course, "lecture_hours", 0) or 0) > 0 or (int(getattr(course, "lecture_hours", 0) or 0) == 0 and int(getattr(course, "lab_hours", 0) or 0) == 0):
                mt.add("lecture")
            if int(getattr(course, "lab_hours", 0) or 0) > 0:
                mt.add("lab")
            course_meeting_types[cid] = mt

        # Existing constraints, grouped by (course_id, meeting_type)
        existing_rows = (
            db.query(models.CourseTimeslot)
            .filter(models.CourseTimeslot.course_id.in_(course_ids))
            .all()
        )
        existing_by_key: dict[tuple[int, str], list[models.CourseTimeslot]] = {}
        for row in existing_rows:
            existing_by_key.setdefault((int(row.course_id), str(row.meeting_type)), []).append(row)

        to_delete: list[models.CourseTimeslot] = []
        to_insert: list[models.CourseTimeslot] = []

        for cid in course_ids:
            meeting_types = course_meeting_types.get(cid, set())
            for mtype in sorted(meeting_types):
                key = (cid, mtype)
                existing_for_key = existing_by_key.get(key, [])

                if args.mode == "fill-missing" and existing_for_key:
                    continue

                if args.mode == "overwrite" and existing_for_key:
                    to_delete.extend(existing_for_key)

                allowed = lecture_ts if mtype == "lecture" else lab_ts
                for ts in allowed:
                    to_insert.append(
                        models.CourseTimeslot(
                            course_id=cid,
                            timeslot_id=int(ts.timeslot_id),
                            meeting_type=mtype,
                            is_required=False,
                        )
                    )

        impacted_courses = sorted({int(r.course_id) for r in to_insert})
        print("CourseTimeslot policy preview")
        print(f"  Term: AY {args.academic_year} Sem {args.semester}")
        print(f"  Policy: {policy.name}")
        print(f"  Mode: {args.mode}")
        print(f"  Days: {', '.join(days)}")
        print(f"  Distinct courses in term: {len(course_ids)}")
        print(f"  Selected lecture timeslots: {len(lecture_ts)}")
        print(f"  Selected lab timeslots: {len(lab_ts)}")
        print(f"  Existing course_timeslots rows (these courses): {len(existing_rows)}")
        print(f"  Courses impacted: {len(impacted_courses)}")
        print(f"  Rows to delete: {len(to_delete)}")
        print(f"  Rows to insert: {len(to_insert)}")

        if not args.apply:
            print("Dry-run only (no DB changes). Re-run with --apply to write.")
            return 0

        # Backup for overwrite mode.
        backup_path: Path | None = None
        if args.mode == "overwrite" and to_delete:
            ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            backup_dir = Path(__file__).resolve().parent / "temp"
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup_path = backup_dir / f"course_timeslots_backup_AY{args.academic_year}_S{args.semester}_{ts}.json"
            backup_payload = [
                {
                    "course_id": int(r.course_id),
                    "timeslot_id": int(r.timeslot_id),
                    "meeting_type": str(r.meeting_type),
                    "is_required": bool(r.is_required),
                }
                for r in to_delete
            ]
            backup_path.write_text(json.dumps(backup_payload, indent=2), encoding="utf-8")

        # Apply deletes then inserts.
        if to_delete:
            delete_ids = [int(r.course_timeslot_id) for r in to_delete if r.course_timeslot_id is not None]
            if delete_ids:
                db.query(models.CourseTimeslot).filter(models.CourseTimeslot.course_timeslot_id.in_(delete_ids)).delete(
                    synchronize_session=False
                )

        # Deduplicate by unique constraint to avoid IntegrityError in weird mixes.
        seen = set()
        final_inserts: list[models.CourseTimeslot] = []
        for r in to_insert:
            key = (int(r.course_id), int(r.timeslot_id), str(r.meeting_type))
            if key in seen:
                continue
            seen.add(key)
            final_inserts.append(r)

        if final_inserts:
            db.add_all(final_inserts)

        db.commit()

        print("Applied successfully.")
        if backup_path is not None:
            print(f"Backup written: {backup_path}")
        return 0

    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
