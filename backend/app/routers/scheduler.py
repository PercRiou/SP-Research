"""
Scheduler (Solver Integration) API endpoints
"""
import sys
import os
import subprocess
import json
import tempfile
import math
from pathlib import Path
from datetime import datetime, date as dt_date, time as dt_time
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app.database import get_db
from app.database import SessionLocal
from app import models, schemas
from app.validators import ScheduleValidator
from app.utils.solver_mapping import get_course_code_from_item, get_room_code_from_item, parse_time_range

router = APIRouter()


def _fmt_time(t: dt_time | None) -> str:
    if not t:
        return "?"
    try:
        return t.strftime("%H:%M")
    except Exception:
        return str(t)


def _fmt_professor_name(prof: models.Professor | None) -> str:
    if not prof:
        return "(no professor)"
    first = (prof.first_name or "").strip()
    last = (prof.last_name or "").strip()
    full = (first + " " + last).strip()
    if full:
        return full
    return f"professor_id={prof.professor_id}"


def _fmt_course_name(course: models.Course | None) -> str:
    if not course:
        return "(unknown course)"
    code = (course.course_code or "").strip()
    name = (course.course_name or "").strip()
    if code and name:
        return f"{code} – {name}"
    if code:
        return code
    if name:
        return name
    return f"course_id={course.course_id}"


def _fmt_room_name(room: models.Room | None) -> str:
    if not room:
        return "(unknown room)"
    code = (room.room_code or "").strip()
    name = (room.room_name or "").strip()
    label = code if code else f"room_id={room.room_id}"
    if name:
        label = f"{label} ({name})"
    return f"{label}, cap={int(room.capacity or 0)}" + (", lab" if bool(room.is_lab) else "")


def _fmt_timeslot_name(ts: models.Timeslot | None) -> str:
    if not ts:
        return "(unknown timeslot)"
    return f"{ts.day_of_week} {_fmt_time(ts.start_time)}-{_fmt_time(ts.end_time)}"


def _fmt_meeting_name(off: models.CourseOffering | None, meeting_type: str) -> str:
    if not off:
        return f"(unknown offering) [{meeting_type}]"

    course = off.course
    prof = off.professor
    section = (str(getattr(off, "section_id", "")) or "").strip()
    sec_part = f" (Section {section})" if section else ""
    prof_part = _fmt_professor_name(prof) if off.professor_id is not None else "(unassigned professor)"
    return f"{_fmt_course_name(course)}{sec_part} [{meeting_type}] – {prof_part}"


def _summarize_hard_violations_for_run(db: Session, solver_run_id: int) -> str:
    """Return a compact, human-readable summary of HARD violations for a run.

    NOTE: Must be called BEFORE deleting generated_schedules (and cascading schedule_violations).
    """
    rows = (
        db.query(
            models.ViolationRule.rule_code,
            models.ViolationRule.rule_name,
            func.count(models.ScheduleViolation.violation_id).label("cnt"),
        )
        .join(models.ScheduleViolation, models.ScheduleViolation.rule_id == models.ViolationRule.rule_id)
        .join(models.GeneratedSchedule, models.ScheduleViolation.schedule_id == models.GeneratedSchedule.schedule_id)
        .filter(
            models.GeneratedSchedule.solver_run_id == solver_run_id,
            models.ViolationRule.constraint_type == "hard",
        )
        .group_by(models.ViolationRule.rule_code, models.ViolationRule.rule_name)
        .order_by(desc("cnt"))
        .limit(5)
        .all()
    )

    if not rows:
        return ""

    lines: list[str] = ["Top hard violations:"]
    for rule_code, rule_name, cnt in rows:
        lines.append(f"- {rule_code} {rule_name}: {int(cnt)}")

        examples = (
            db.query(models.ScheduleViolation, models.GeneratedSchedule)
            .join(models.ViolationRule, models.ScheduleViolation.rule_id == models.ViolationRule.rule_id)
            .join(models.GeneratedSchedule, models.ScheduleViolation.schedule_id == models.GeneratedSchedule.schedule_id)
            .filter(
                models.GeneratedSchedule.solver_run_id == solver_run_id,
                models.ViolationRule.rule_code == rule_code,
            )
            .limit(2)
            .all()
        )
        for sv, sched in examples:
            off = db.query(models.CourseOffering).filter(models.CourseOffering.offering_id == sched.offering_id).first()
            room = db.query(models.Room).filter(models.Room.room_id == sched.room_id).first()
            ts = None
            if sched.timeslot_id is not None:
                ts = db.query(models.Timeslot).filter(models.Timeslot.timeslot_id == sched.timeslot_id).first()

            lines.append(
                f"  • {_fmt_meeting_name(off, str(getattr(sched, 'meeting_type', '')))} @ {_fmt_room_name(room)} / {_fmt_timeslot_name(ts)}"
            )

    return "\n".join(lines)


def _times_overlap(a_start: dt_time, a_end: dt_time, b_start: dt_time, b_end: dt_time) -> bool:
    return not (a_end <= b_start or b_end <= a_start)


def _build_overlapping_timeslot_pairs(timeslots: list[models.Timeslot]) -> list[tuple[int, int]]:
    pairs: list[tuple[int, int]] = []
    # Same-day overlaps only
    ts_sorted = sorted(timeslots, key=lambda t: (str(t.day_of_week), t.start_time, t.end_time, t.timeslot_id))
    for i in range(len(ts_sorted)):
        for j in range(i + 1, len(ts_sorted)):
            t1 = ts_sorted[i]
            t2 = ts_sorted[j]
            if t1.day_of_week != t2.day_of_week:
                # sorted by day; safe to break once day changes
                break
            if _times_overlap(t1.start_time, t1.end_time, t2.start_time, t2.end_time):
                pairs.append((t1.timeslot_id, t2.timeslot_id))
    return pairs


def _build_adjacent_timeslot_pairs(timeslots: list[models.Timeslot]) -> list[tuple[int, int]]:
    """Return (t1, t2) where t1 ends exactly when t2 starts on the same day."""
    pairs: list[tuple[int, int]] = []
    ts_sorted = sorted(timeslots, key=lambda t: (str(t.day_of_week), t.start_time, t.end_time, t.timeslot_id))
    by_day: dict[str, list[models.Timeslot]] = {}
    for t in ts_sorted:
        by_day.setdefault(str(t.day_of_week), []).append(t)

    for day, day_ts in by_day.items():
        for i in range(len(day_ts) - 1):
            t1 = day_ts[i]
            t2 = day_ts[i + 1]
            if t1.end_time == t2.start_time:
                pairs.append((t1.timeslot_id, t2.timeslot_id))
    return pairs


def _shared_vars(a: list, b: list) -> list:
    """Return variables that appear in both lists (preserves duplicates in neither)."""
    if not a or not b:
        return []
    b_ids = {id(v) for v in b}
    return [v for v in a if id(v) in b_ids]


def _build_consecutive_triplets(timeslots: list[models.Timeslot]) -> list[tuple[int, int, int]]:
    """Return (t1, t2, t3) where t1->t2 and t2->t3 are adjacent on the same day."""
    triplets: list[tuple[int, int, int]] = []
    ts_sorted = sorted(timeslots, key=lambda t: (str(t.day_of_week), t.start_time, t.end_time, t.timeslot_id))
    by_day: dict[str, list[models.Timeslot]] = {}
    for t in ts_sorted:
        by_day.setdefault(str(t.day_of_week), []).append(t)

    for day, day_ts in by_day.items():
        for i in range(len(day_ts) - 2):
            t1 = day_ts[i]
            t2 = day_ts[i + 1]
            t3 = day_ts[i + 2]
            if t1.end_time == t2.start_time and t2.end_time == t3.start_time:
                triplets.append((t1.timeslot_id, t2.timeslot_id, t3.timeslot_id))
    return triplets


def _term_start_date(academic_year: int, semester: int) -> dt_date:
    """Convert (academic_year start, semester) to an approximate term start date.

    Assumption (can be adjusted):
    - Semester 1 starts on Sep 1 of academic_year (AY YYYY-YYYY+1)
    - Semester 2 starts on Jan 1 of academic_year+1
    """
    if semester == 2:
        return dt_date(academic_year + 1, 1, 1)
    return dt_date(academic_year, 9, 1)


def _query_offerings_for_term(db: Session, *, academic_year: int, semester: int) -> list[models.CourseOffering]:
    """Offerings for the requested academic year and semester.

    Note: We intentionally do NOT filter by CurriculumVersion.active_from/active_until here.
    A course offering already pins the applicable curriculum version (cohort-specific).
    Older curriculum versions may be marked inactive once the final cohort graduates, but
    solver runs for historical terms should still be able to schedule the offerings that
    exist in that term.
    """
    return (
        db.query(models.CourseOffering)
        .filter(
            models.CourseOffering.academic_year == academic_year,
            models.CourseOffering.semester == semester,
        )
        .all()
    )


def _validate_offerings_mastery(db: Session, offerings: list[models.CourseOffering]) -> list[str]:
    """Validate that professor assignment and curriculum mapping are consistent for each offering.

    Minimal mastery rule (based on existing schema): professor.department_id must be one of the
    course's mapped departments (course_departments). Curriculum version department must also match.
    """
    if not offerings:
        return []

    errors: list[str] = []
    for off in offerings:
        # Load related entities (relationships exist on the ORM model)
        prof = off.professor
        course = off.course
        curr = off.curriculum_version
        if not prof or not course or not curr:
            continue

        course_depts = db.query(models.CourseDepartment).filter(models.CourseDepartment.course_id == off.course_id).all()
        course_dept_ids = {cd.department_id for cd in course_depts}
        if not course_dept_ids:
            continue

        if prof.department_id not in course_dept_ids:
            errors.append(
                f"offering_id={off.offering_id}: professor_id={prof.professor_id} department_id={prof.department_id} "
                f"not in course_departments={sorted(course_dept_ids)}"
            )

        if curr.department_id not in course_dept_ids:
            errors.append(
                f"offering_id={off.offering_id}: curriculum_version_id={curr.curriculum_version_id} department_id={curr.department_id} "
                f"not in course_departments={sorted(course_dept_ids)}"
            )

    return errors


def _validate_oversize_requires_multiple_sections(db: Session, offerings: list[models.CourseOffering]) -> list[str]:
    """HC11 preflight: oversize courses must have 2+ sections.

    Interprets "oversize" as: expected_student_count exceeds the maximum capacity of any compatible room.
    """
    if not offerings:
        return []

    rooms = db.query(models.Room).all()
    if not rooms:
        return []

    max_any_capacity = max(int(r.capacity or 0) for r in rooms)
    max_lab_capacity = max((int(r.capacity or 0) for r in rooms if bool(r.is_lab)), default=0)

    by_course: dict[int, list[models.CourseOffering]] = {}
    for off in offerings:
        by_course.setdefault(off.course_id, []).append(off)

    errors: list[str] = []
    for course_id, offs in by_course.items():
        section_count = len({o.section_id for o in offs})
        for off in offs:
            expected = int(getattr(off, "expected_student_count", 0) or 0)
            if expected <= 0:
                continue
            course = off.course
            lab_hours = int(getattr(course, "lab_hours", 0) or 0) if course else 0
            lecture_hours = int(getattr(course, "lecture_hours", 0) or 0) if course else 0

            # Check against lecture feasibility
            if lecture_hours > 0 and expected > max_any_capacity and section_count < 2:
                errors.append(f"course_id={course_id} expected_student_count={expected} exceeds max_room_capacity={max_any_capacity} but has only {section_count} section(s)")
                break

            # Check against lab feasibility when the course has a lab component
            if lab_hours > 0 and expected > max_lab_capacity and section_count < 2:
                errors.append(f"course_id={course_id} lab expected_student_count={expected} exceeds max_lab_room_capacity={max_lab_capacity} but has only {section_count} section(s)")
                break

    return errors


def _compute_capacity_limits(db: Session) -> tuple[int, int]:
    rooms = db.query(models.Room).all()
    if not rooms:
        return 0, 0
    max_any_capacity = max(int(r.capacity or 0) for r in rooms)
    max_lab_capacity = max((int(r.capacity or 0) for r in rooms if bool(r.is_lab)), default=0)
    return max_any_capacity, max_lab_capacity


def _default_expected_students(
    *,
    course: models.Course | None,
    max_any_capacity: int,
    max_lab_capacity: int,
) -> int:
    """Best-effort default when expected_student_count is missing.

    We keep it conservative so it doesn't accidentally exceed feasible room capacities.
    """
    if max_any_capacity <= 0:
        return 0

    has_lab = bool(course and int(getattr(course, "lab_hours", 0) or 0) > 0)
    limit = max_lab_capacity if has_lab else max_any_capacity
    if limit <= 0:
        return 0

    # Heuristic: default class size by year level, capped to room feasibility.
    year_level = int(getattr(course, "year_level", 0) or 0) if course else 0
    if year_level <= 1:
        base = 40
    elif year_level == 2:
        base = 35
    elif year_level == 3:
        base = 30
    else:
        base = 25
    return int(min(base, limit))


def _generate_next_section_id(*, existing: set[str], base: str) -> str:
    """Generate a short, unique section_id within 10 chars.

    Tries numeric suffix based on the original section first (e.g., A -> A1, BSCS1A -> BSCS1A1),
    then falls back to single letters A..Z, then a longer numeric fallback.
    """
    base = (base or "S")
    for n in range(1, 1000):
        suffix = str(n)
        trimmed = base[: max(1, 10 - len(suffix))]
        candidate = f"{trimmed}{suffix}"
        if candidate not in existing and len(candidate) <= 10:
            return candidate

    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    for ch in letters:
        if ch not in existing:
            return ch

    # Extremely unlikely; last-resort deterministic value.
    candidate = (base[:9] + "X") if len(base) >= 9 else (base + "X")
    if len(candidate) > 10:
        candidate = candidate[:10]
    return candidate


def _auto_fix_expected_and_split_oversize_offerings(
    db: Session,
    *,
    offerings: list[models.CourseOffering],
) -> int:
    """Ensure offerings have expected_student_count and split oversize offerings into multiple sections.

    Rule:
    - If expected_student_count is missing/<=0, fill with a conservative default.
    - If expected_student_count exceeds feasible max capacity (lab-aware), split the offering into
      N offerings (new section_ids) so each section <= capacity.

    Returns the number of new offerings created.
    """
    if not offerings:
        return 0

    max_any_capacity, max_lab_capacity = _compute_capacity_limits(db)
    if max_any_capacity <= 0:
        return 0

    # Build quick lookup of existing section ids per (course_id, year, semester)
    existing_by_term_course: dict[tuple[int, int, int], set[str]] = {}
    for off in offerings:
        key = (int(off.course_id), int(off.academic_year), int(off.semester))
        existing_by_term_course.setdefault(key, set()).add(str(off.section_id))

    created = 0
    for off in offerings:
        course = off.course
        has_lab = bool(course and int(getattr(course, "lab_hours", 0) or 0) > 0)
        capacity_limit = max_lab_capacity if has_lab else max_any_capacity

        # If we have lab offerings but no lab rooms, keep behavior as a clear failure later.
        if has_lab and capacity_limit <= 0:
            continue

        expected = int(getattr(off, "expected_student_count", 0) or 0)
        if expected <= 0:
            expected = _default_expected_students(
                course=course,
                max_any_capacity=max_any_capacity,
                max_lab_capacity=max_lab_capacity,
            )
            if expected > 0:
                off.expected_student_count = expected
                db.add(off)

        if expected <= 0 or capacity_limit <= 0 or expected <= capacity_limit:
            continue

        # Split into multiple sections.
        sections_needed = int(math.ceil(expected / float(capacity_limit)))
        if sections_needed <= 1:
            continue

        base_size = expected // sections_needed
        remainder = expected % sections_needed
        sizes = [base_size + (1 if i < remainder else 0) for i in range(sections_needed)]

        term_course_key = (int(off.course_id), int(off.academic_year), int(off.semester))
        existing = existing_by_term_course.setdefault(term_course_key, set())

        # Update the original offering to the first size.
        off.expected_student_count = int(sizes[0])
        db.add(off)

        base_section = str(off.section_id)
        for idx in range(1, sections_needed):
            new_section_id = _generate_next_section_id(existing=existing, base=base_section)
            existing.add(new_section_id)

            new_off = models.CourseOffering(
                course_id=off.course_id,
                professor_id=off.professor_id,
                is_professor_locked=bool(getattr(off, "is_professor_locked", True)),
                locked_lecture_room_id=None,
                locked_lecture_timeslot_id=None,
                locked_lab_room_id=None,
                locked_lab_timeslot_id=None,
                lecture_pattern=getattr(off, "lecture_pattern", None),
                lab_pattern=getattr(off, "lab_pattern", None),
                curriculum_version_id=off.curriculum_version_id,
                academic_year=off.academic_year,
                semester=off.semester,
                section_id=new_section_id,
                expected_student_count=int(sizes[idx]),
                notes=getattr(off, "notes", None),
            )
            db.add(new_off)
            created += 1

    if created:
        db.commit()
    else:
        # Commit expected_student_count fills if we changed any.
        db.commit()

    return created


def _run_lp_solver_from_db(
    db: Session,
    *,
    academic_year: int,
    semester: int,
    solver_run: models.SolverRun,
    time_limit_seconds: int = 1200,
) -> models.SolverRun:
    import time as _time
    import pulp as lp

    start = _time.time()

    offerings = _query_offerings_for_term(db, academic_year=academic_year, semester=semester)
    # Defensive: split oversize offerings into multiple sections before building room candidates.
    # This prevents failures like: "No compatible rooms ... students=178" when max room capacity is smaller.
    created_sections = _auto_fix_expected_and_split_oversize_offerings(db, offerings=offerings)
    if created_sections:
        offerings = _query_offerings_for_term(db, academic_year=academic_year, semester=semester)
    if not offerings:
        solver_run.status = "failed"
        solver_run.error_message = "No course offerings found for this academic year/semester"
        db.commit()
        db.refresh(solver_run)
        return solver_run

    # HC14 (schema-backed): offerings may be unlocked from a fixed professor.
    # The current LP model assumes professor is fixed per offering, so we do a minimal
    # deterministic assignment for unlocked offerings with professor_id=NULL.
    any_missing_professor = any(o.professor_id is None for o in offerings)
    if any_missing_professor:
        all_professors = db.query(models.Professor).all()
        if not all_professors:
            solver_run.status = "failed"
            solver_run.error_message = "No professors found to assign to unlocked offerings."
            db.commit()
            db.refresh(solver_run)
            return solver_run

        for off in offerings:
            if off.professor_id is not None:
                continue
            if bool(getattr(off, "is_professor_locked", True)):
                solver_run.status = "failed"
                solver_run.error_message = (
                    f"{_fmt_meeting_name(off, 'lecture')}: offering is locked to a professor but professor is not assigned."
                )
                db.commit()
                db.refresh(solver_run)
                return solver_run

            course_depts = db.query(models.CourseDepartment).filter(models.CourseDepartment.course_id == off.course_id).all()
            allowed_dept_ids = {cd.department_id for cd in course_depts}
            if allowed_dept_ids:
                candidates = [p for p in all_professors if p.department_id in allowed_dept_ids]
            else:
                candidates = list(all_professors)

            if not candidates:
                solver_run.status = "failed"
                solver_run.error_message = (
                    f"{_fmt_meeting_name(off, 'lecture')}: no eligible professors found (mastery mismatch / no matching departments)."
                )
                db.commit()
                db.refresh(solver_run)
                return solver_run

            candidates.sort(key=lambda p: p.professor_id)
            off.professor_id = candidates[0].professor_id
            db.add(off)

        db.commit()

    rooms = db.query(models.Room).all()
    timeslots = db.query(models.Timeslot).filter(models.Timeslot.is_blocked == False).all()  # noqa: E712
    if not rooms or not timeslots:
        solver_run.status = "failed"
        solver_run.error_message = "Missing rooms or available timeslots to schedule."
        db.commit()
        db.refresh(solver_run)
        return solver_run

    overlap_pairs = _build_overlapping_timeslot_pairs(timeslots)

    # Day-pairing patterns: prefer MW / TTh / FriSat when possible.
    # Standalone meetings are still allowed on any day.
    timeslot_by_id: dict[int, models.Timeslot] = {int(t.timeslot_id): t for t in timeslots}
    timeslot_key_to_id: dict[tuple[str, dt_time, dt_time], int] = {
        (str(t.day_of_week), t.start_time, t.end_time): int(t.timeslot_id) for t in timeslots
    }
    pair_start_to_other_day: dict[str, str] = {
        "Monday": "Wednesday",
        "Tuesday": "Thursday",
        "Friday": "Saturday",
    }
    pair_pattern_by_start_day: dict[str, str] = {
        "Monday": "MW",
        "Tuesday": "TTh",
        "Friday": "FriSat",
    }

    # Preload restrictions/preferences
    course_ids = {o.course_id for o in offerings}
    professor_ids = {o.professor_id for o in offerings if o.professor_id is not None}

    course_timeslots = db.query(models.CourseTimeslot).filter(models.CourseTimeslot.course_id.in_(course_ids)).all()
    course_ts_map: dict[tuple[int, str], list[models.CourseTimeslot]] = {}
    for row in course_timeslots:
        course_ts_map.setdefault((row.course_id, str(row.meeting_type)), []).append(row)

    prof_ts = db.query(models.ProfessorTimeslot).filter(models.ProfessorTimeslot.professor_id.in_(professor_ids)).all()
    forbidden_set = {(pt.professor_id, pt.timeslot_id) for pt in prof_ts if pt.constraint_type == "forbidden"}
    fixed_map: dict[int, set[int]] = {}
    preferred_map: dict[int, set[int]] = {}
    for pt in prof_ts:
        if pt.constraint_type == "preferred":
            preferred_map.setdefault(pt.professor_id, set()).add(pt.timeslot_id)
        elif pt.constraint_type == "fixed":
            fixed_map.setdefault(pt.professor_id, set()).add(pt.timeslot_id)

    # Note: room primary-owner preference is intentionally not modeled here because the thesis soft constraints
    # list only SC1–SC3.

    # Build candidate assignments per meeting component
    # meeting_key = (offering_id, meeting_type)
    meeting_keys: list[tuple[int, str]] = []
    meeting_required_hours: dict[tuple[int, str], float] = {}
    meeting_professor: dict[tuple[int, str], int] = {}
    meeting_section: dict[tuple[int, str], str] = {}
    meeting_locked_room: dict[tuple[int, str], int | None] = {}
    meeting_locked_timeslot: dict[tuple[int, str], int | None] = {}

    for off in offerings:
        course = off.course
        if not course:
            continue

        expected_students = int(getattr(off, "expected_student_count", 0) or 0)
        prof_id = off.professor_id
        section_id = str(getattr(off, "section_id", "") or "").strip().upper()

        # Model lecture + lab as separate meetings when hours > 0
        if int(getattr(course, "lecture_hours", 0) or 0) > 0:
            mk = (off.offering_id, "lecture")
            meeting_keys.append(mk)
            meeting_required_hours[mk] = float(course.lecture_hours)
            meeting_professor[mk] = prof_id
            meeting_section[mk] = section_id

        if int(getattr(course, "lab_hours", 0) or 0) > 0:
            mk = (off.offering_id, "lab")
            meeting_keys.append(mk)
            meeting_required_hours[mk] = float(course.lab_hours)
            meeting_professor[mk] = prof_id
            meeting_section[mk] = section_id

        # If no explicit hours, fall back to a single lecture meeting (keeps legacy seed data working)
        if int(getattr(course, "lecture_hours", 0) or 0) == 0 and int(getattr(course, "lab_hours", 0) or 0) == 0:
            mk = (off.offering_id, "lecture")
            meeting_keys.append(mk)
            meeting_required_hours[mk] = float(getattr(course, "units", 1) or 1)
            meeting_professor[mk] = prof_id
            meeting_section[mk] = section_id

    if not meeting_keys:
        solver_run.status = "failed"
        solver_run.error_message = "No schedulable meeting components found for offerings (missing lecture_hours/lab_hours)."
        db.commit()
        db.refresh(solver_run)
        return solver_run

    adjacent_pairs = _build_adjacent_timeslot_pairs(timeslots)
    triplets = _build_consecutive_triplets(timeslots)

    # candidates[(offering_id, meeting_type)] -> list[(room_id, timeslot_id)]
    candidates: dict[tuple[int, str], list[tuple[int, int]]] = {}
    # soft penalties per assignment
    penalty_nonpreferred: dict[tuple[int, str, int, int], int] = {}
    penalty_custodian: dict[tuple[int, str, int, int], int] = {}

    offering_by_id: dict[int, models.CourseOffering] = {o.offering_id: o for o in offerings}

    def _constrained_meetings_summary(limit: int = 10) -> str:
        items = sorted(((k, len(v)) for k, v in candidates.items()), key=lambda x: x[1])
        items = items[:limit]
        if not items:
            return ""
        lines = ["Most constrained meetings (fewest options):"]
        for (off_id, mtype), n in items:
            off = offering_by_id.get(off_id)
            lines.append(f"- {_fmt_meeting_name(off, mtype)}: {int(n)} option(s)")
        return "\n".join(lines)

    def _diagnose_infeasibility(limit: int = 10) -> str:
        """Best-effort diagnostics for LP infeasibility.

        This is intentionally heuristic (necessary-but-not-sufficient checks) but aims to surface
        obvious hard conflicts like forced timeslot collisions for a professor/section or locked
        room+timeslot clashes.
        """

        def mk_label(mk: tuple[int, str]) -> str:
            off_id, mtype = mk
            return _fmt_meeting_name(offering_by_id.get(off_id), mtype)

        if not candidates:
            return ""

        def fmt_time(t: dt_time) -> str:
            try:
                return t.strftime("%H:%M")
            except Exception:
                return str(t)

        timeslot_label_by_id: dict[int, str] = {}
        for ts in timeslots:
            timeslot_label_by_id[int(ts.timeslot_id)] = f"{ts.day_of_week} {fmt_time(ts.start_time)}-{fmt_time(ts.end_time)}"

        room_label_by_id: dict[int, str] = {int(r.room_id): str(getattr(r, "room_code", r.room_id)) for r in rooms}

        def ts_label(ts_id: int) -> str:
            return timeslot_label_by_id.get(int(ts_id), f"timeslot_id={int(ts_id)}")

        total_pairs = sum(len(v) for v in candidates.values())
        meeting_count = len(candidates)
        avg_options = (total_pairs / meeting_count) if meeting_count else 0

        lecture_meetings = sum(1 for _off_id, mt in candidates.keys() if str(mt) == "lecture")
        lab_meetings = sum(1 for _off_id, mt in candidates.keys() if str(mt) == "lab")
        required_occupied_slots_min = int(lecture_meetings + 2 * lab_meetings)
        room_timeslot_capacity = int(len(rooms) * len(timeslots))

        # -----------------------------------------------------
        # Capacity heuristics for consecutive-class constraints
        # -----------------------------------------------------
        # HC7/HC8: no 3 consecutive classes (same-day adjacency chains)
        # For a chain of length n, max occupied slots without 3 consecutive is n - floor(n/3).
        # HC9: no 2 consecutive labs. For a chain of length n, max occupied labs is ceil(n/2).

        def _day_chains(day_ts: list[models.Timeslot]) -> list[int]:
            if not day_ts:
                return []
            ordered = sorted(day_ts, key=lambda t: (t.start_time, t.end_time, int(t.timeslot_id)))
            chains: list[int] = []
            current = 1
            for i in range(len(ordered) - 1):
                if ordered[i].end_time == ordered[i + 1].start_time:
                    current += 1
                else:
                    chains.append(current)
                    current = 1
            chains.append(current)
            return chains

        def _max_no_three_consecutive(n: int) -> int:
            if n <= 0:
                return 0
            return int(n - (n // 3))

        def _max_no_two_consecutive(n: int) -> int:
            if n <= 0:
                return 0
            return int((n + 1) // 2)

        by_day: dict[str, list[models.Timeslot]] = {}
        for ts in timeslots:
            by_day.setdefault(str(ts.day_of_week), []).append(ts)

        hc7_capacity_week = 0
        hc9_lab_capacity_week = 0
        lab_double_block_slots_per_week = 0
        chains_debug: list[str] = []
        for day, day_ts in sorted(by_day.items(), key=lambda kv: kv[0]):
            chains = _day_chains(day_ts)
            if not chains:
                continue
            hc7_day = sum(_max_no_three_consecutive(n) for n in chains)
            hc9_day = sum(_max_no_two_consecutive(n) for n in chains)
            lab_blocks_day = sum(int(n // 2) for n in chains)
            hc7_capacity_week += hc7_day
            hc9_lab_capacity_week += hc9_day
            lab_double_block_slots_per_week += lab_blocks_day
            chains_debug.append(
                f"- {day}: timeslots={len(day_ts)}, chains={chains}, HC7max={hc7_day}, HC9labmax={hc9_day}, Lab2SlotBlocksMax={lab_blocks_day}"
            )

        # Meeting counts per professor/section.
        # NOTE (LP model specifics): labs are modeled as 2 consecutive timeslots (z vars), so they
        # consume 2 occupied slots. Lectures can be single-slot (x) or paired-days (y) but pairing
        # is a soft preference, so the minimum required occupied slots for feasibility is:
        #   occupied_slots_min = lecture_count * 1 + lab_count * 2
        prof_meeting_counts: dict[int, int] = {}
        prof_lab_counts: dict[int, int] = {}
        prof_lecture_counts: dict[int, int] = {}
        section_meeting_counts: dict[str, int] = {}
        section_lab_counts: dict[str, int] = {}
        section_lecture_counts: dict[str, int] = {}
        for mk in candidates.keys():
            _, mtype = mk
            prof_id = meeting_professor.get(mk)
            section_id = meeting_section.get(mk)
            if prof_id is not None:
                pid = int(prof_id)
                prof_meeting_counts[pid] = prof_meeting_counts.get(pid, 0) + 1
                if str(mtype) == "lab":
                    prof_lab_counts[pid] = prof_lab_counts.get(pid, 0) + 1
                elif str(mtype) == "lecture":
                    prof_lecture_counts[pid] = prof_lecture_counts.get(pid, 0) + 1
            if section_id is not None:
                sid = str(section_id)
                section_meeting_counts[sid] = section_meeting_counts.get(sid, 0) + 1
                if str(mtype) == "lab":
                    section_lab_counts[sid] = section_lab_counts.get(sid, 0) + 1
                elif str(mtype) == "lecture":
                    section_lecture_counts[sid] = section_lecture_counts.get(sid, 0) + 1

        prof_required_slots: dict[int, int] = {}
        for pid in prof_meeting_counts.keys():
            prof_required_slots[pid] = int(prof_lecture_counts.get(pid, 0) + 2 * prof_lab_counts.get(pid, 0))

        section_required_slots: dict[str, int] = {}
        for sid in section_meeting_counts.keys():
            section_required_slots[sid] = int(section_lecture_counts.get(sid, 0) + 2 * section_lab_counts.get(sid, 0))

        def _top_over_capacity(items: list[tuple[str, int, int]], header: str) -> list[str]:
            over = [it for it in items if it[1] > it[2]]
            if not over:
                return []
            over.sort(key=lambda x: (x[1] - x[2]), reverse=True)
            lines = [header]
            for label, cnt, cap in over[:limit]:
                lines.append(f"- {label}: meetings={cnt} > capacity={cap}")
            return lines

        # Derive per-meeting timeslot options (ignoring rooms)
        ts_options: dict[tuple[int, str], set[int]] = {}
        for mk, pairs in candidates.items():
            ts_options[mk] = {int(ts_id) for _, ts_id in pairs}

        forced_ts_meetings = [mk for mk, ts_set in ts_options.items() if len(ts_set) == 1]
        forced_pair_meetings = [mk for mk, pairs in candidates.items() if len(pairs) == 1]
        locked_ts_meetings = [mk for mk, ts_id in meeting_locked_timeslot.items() if ts_id is not None]
        locked_room_meetings = [mk for mk, room_id in meeting_locked_room.items() if room_id is not None]

        # Forced-timeslot collisions
        prof_forced: dict[str, list[tuple[int, str]]] = {}
        sect_forced: dict[str, list[tuple[int, str]]] = {}
        for mk in forced_ts_meetings:
            ts_id = next(iter(ts_options[mk]))
            prof_id = meeting_professor.get(mk)
            section_id = meeting_section.get(mk)
            if prof_id is not None:
                prof_forced.setdefault(f"professor_id={int(prof_id)}, timeslot={ts_label(int(ts_id))}", []).append(mk)
            if section_id is not None:
                sect_forced.setdefault(f"section_id={str(section_id)}, timeslot={ts_label(int(ts_id))}", []).append(mk)

        room_forced: dict[str, list[tuple[int, str]]] = {}
        for mk in forced_pair_meetings:
            room_id, ts_id = candidates[mk][0]
            room_forced.setdefault(
                f"room={room_label_by_id.get(int(room_id), int(room_id))}, timeslot={ts_label(int(ts_id))}",
                [],
            ).append(mk)

        def _top_conflicts(conflicts: dict[object, list[tuple[int, str]]], header: str) -> list[str]:
            items = [(k, v) for k, v in conflicts.items() if len(v) > 1]
            if not items:
                return []
            items.sort(key=lambda kv: len(kv[1]), reverse=True)
            lines = [header]
            for k, v in items[:limit]:
                names = ", ".join(mk_label(mk) for mk in v[:5])
                extra = f" (+{len(v) - 5} more)" if len(v) > 5 else ""
                lines.append(f"- {k}: {len(v)} forced clash(es): {names}{extra}")
            return lines

        # Scarcity heuristic: meetings vs unique timeslots (ignoring rooms)
        prof_meetings: dict[int, list[tuple[int, str]]] = {}
        prof_ts_union: dict[int, set[int]] = {}
        for mk in candidates.keys():
            prof_id = meeting_professor.get(mk)
            if prof_id is None:
                continue
            pid = int(prof_id)
            prof_meetings.setdefault(pid, []).append(mk)
            prof_ts_union.setdefault(pid, set()).update(ts_options.get(mk, set()))

        scarce_profs = []
        for pid, mks in prof_meetings.items():
            ts_cnt = len(prof_ts_union.get(pid, set()))
            scarce_profs.append((pid, len(mks), ts_cnt))
        scarce_profs.sort(key=lambda x: (x[2] - x[1], x[2]), reverse=False)

        lab_room_count = sum(1 for r in rooms if bool(getattr(r, "is_lab", False)))
        lab_2slot_block_capacity_total = int(lab_room_count * lab_double_block_slots_per_week)

        lines = [
            "Infeasibility diagnostics (heuristics):",
            f"- meetings={meeting_count}, total_candidate_pairs={total_pairs}, avg_options_per_meeting={avg_options:.1f}",
            f"- lecture_meetings={lecture_meetings}, lab_meetings={lab_meetings}, required_occupied_slots_min(lecture=1,lab=2)={required_occupied_slots_min}",
            f"- total_room_timeslot_capacity={room_timeslot_capacity} (=rooms*timeslots)",
            f"- lab_rooms={lab_room_count}, lab_2slot_block_capacity_total={lab_2slot_block_capacity_total} (=lab_rooms*sum_floor(chain/2))",
            f"- forced_timeslot_meetings={len(forced_ts_meetings)}, forced_single_pair_meetings={len(forced_pair_meetings)}",
            f"- locked_timeslot_meetings={len(locked_ts_meetings)}, locked_room_meetings={len(locked_room_meetings)}",
            f"- HC7/HC8 theoretical weekly capacity (no 3 consecutive)={hc7_capacity_week}",
            f"- HC9 theoretical weekly lab capacity (no consecutive labs)={hc9_lab_capacity_week}",
        ]

        if lab_meetings and lab_2slot_block_capacity_total and lab_meetings > lab_2slot_block_capacity_total:
            lines.append(
                f"Necessary infeasibility (lab room capacity, lab=2-slot): lab_meetings={lab_meetings} > lab_2slot_block_capacity_total={lab_2slot_block_capacity_total}"
            )

        if chains_debug:
            lines.append("Timeslot chains by day (for consecutive constraints):")
            lines += chains_debug[: min(len(chains_debug), limit)]

        lines += _top_conflicts(prof_forced, "Potential hard conflicts: professor forced-timeslot collisions")
        lines += _top_conflicts(sect_forced, "Potential hard conflicts: section forced-timeslot collisions")
        lines += _top_conflicts(room_forced, "Potential hard conflicts: room forced (room,timeslot) collisions")

        # Capacity violations are necessary conditions for infeasibility under HC7/HC8/HC9.
        lines += _top_over_capacity(
            [(f"professor_id={pid}", cnt, hc7_capacity_week) for pid, cnt in prof_meeting_counts.items()],
            "Necessary infeasibility: professor meetings exceed HC7/HC8 capacity",
        )
        lines += _top_over_capacity(
            [(f"section_id={sid}", cnt, hc7_capacity_week) for sid, cnt in section_meeting_counts.items()],
            "Necessary infeasibility: section meetings exceed HC7/HC8 capacity",
        )
        lines += _top_over_capacity(
            [(f"professor_id={pid}", cnt, hc7_capacity_week) for pid, cnt in prof_required_slots.items()],
            "Necessary infeasibility: professor minimum required occupied slots (lecture=1, lab=2) exceed HC7/HC8 capacity",
        )
        lines += _top_over_capacity(
            [(f"section_id={sid}", cnt, hc7_capacity_week) for sid, cnt in section_required_slots.items()],
            "Necessary infeasibility: section minimum required occupied slots (lecture=1, lab=2) exceed HC7/HC8 capacity",
        )
        lines += _top_over_capacity(
            [(f"professor_id={pid}", cnt, hc9_lab_capacity_week) for pid, cnt in prof_lab_counts.items()],
            "Necessary infeasibility: professor lab meetings exceed HC9 capacity",
        )
        lines += _top_over_capacity(
            [(f"section_id={sid}", cnt, hc9_lab_capacity_week) for sid, cnt in section_lab_counts.items()],
            "Necessary infeasibility: section lab meetings exceed HC9 capacity",
        )

        scarcity_lines = []
        for pid, m_cnt, ts_cnt in [x for x in scarce_profs if x[1] > 1][:limit]:
            if ts_cnt == 0:
                continue
            if m_cnt > ts_cnt:
                scarcity_lines.append(f"- professor_id={pid}: meetings={m_cnt} > unique_timeslots_available={ts_cnt} (necessary infeasibility condition)")
        if scarcity_lines:
            lines.append("Scarcity warnings: professors with fewer unique timeslots than meetings")
            lines += scarcity_lines

        return "\n".join(lines)

    for mk in meeting_keys:
        off_id, meeting_type = mk
        off = offering_by_id.get(off_id)
        if not off or not off.course:
            continue

        prof_id = meeting_professor[mk]
        required_hours = meeting_required_hours.get(mk, 0.0)
        expected_students = int(getattr(off, "expected_student_count", 0) or 0)

        # HC15/HC16 (schema-backed offering locks): locked room/timeslot per meeting type
        locked_room_id = None
        locked_timeslot_id = None
        if meeting_type == "lecture":
            locked_room_id = getattr(off, "locked_lecture_room_id", None)
            locked_timeslot_id = getattr(off, "locked_lecture_timeslot_id", None)
        elif meeting_type == "lab":
            locked_room_id = getattr(off, "locked_lab_room_id", None)
            locked_timeslot_id = getattr(off, "locked_lab_timeslot_id", None)

        meeting_locked_room[mk] = int(locked_room_id) if locked_room_id else None
        meeting_locked_timeslot[mk] = int(locked_timeslot_id) if locked_timeslot_id else None

        ts_rows = course_ts_map.get((off.course_id, meeting_type), [])
        required_ids: set[int] = set()
        allowed_ids: set[int] = set()
        if not ts_rows:
            allowed_ts_ids = {t.timeslot_id for t in timeslots}
            allowed_ids = set(allowed_ts_ids)
        else:
            required_ids = {int(r.timeslot_id) for r in ts_rows if bool(r.is_required)}
            allowed_ids = {int(r.timeslot_id) for r in ts_rows}
            allowed_ts_ids = required_ids if required_ids else allowed_ids

        # Professor fixed availability: if fixed rows exist, only those are allowed
        fixed_allowed = fixed_map.get(prof_id)
        if fixed_allowed:
            before_fixed = set(allowed_ts_ids)
            allowed_ts_ids = allowed_ts_ids.intersection(fixed_allowed)
            # Defensive: if fixed availability makes this meeting impossible, ignore it.
            if not allowed_ts_ids:
                allowed_ts_ids = before_fixed

        if locked_timeslot_id:
            allowed_ts_ids = allowed_ts_ids.intersection({int(locked_timeslot_id)})

        # NOTE(HC6): do not hard-filter by course lecture_hours/lab_hours here.
        # In the current DB seed, lecture_hours/lab_hours represent total contact hours per term (e.g., 45),
        # while timeslots are 1.5h blocks. Modeling correct-duration properly requires multi-meeting patterns.

        room_candidates: list[models.Room] = []
        for room in rooms:
            if locked_room_id and room.room_id != int(locked_room_id):
                continue
            if meeting_type == "lab" and not room.is_lab:
                continue
            if expected_students and room.capacity < expected_students:
                continue
            room_candidates.append(room)

        if not room_candidates:
            max_lecture_cap = max((int(r.capacity or 0) for r in rooms if not bool(r.is_lab)), default=0)
            max_lab_cap = max((int(r.capacity or 0) for r in rooms if bool(r.is_lab)), default=0)
            max_cap = max_lab_cap if meeting_type == "lab" else max_lecture_cap
            solver_run.status = "failed"
            solver_run.error_message = (
                f"No compatible rooms for {_fmt_meeting_name(off, meeting_type)}.\n"
                f"Details: expected_students={expected_students}, requires_lab_room={meeting_type == 'lab'}, max_compatible_room_capacity={max_cap}."
            )
            db.commit()
            db.refresh(solver_run)
            return solver_run

        pairs: list[tuple[int, int]] = []
        total_timeslots = len(timeslots)
        allowed_count = len(allowed_ts_ids)
        forbidden_within_allowed = sum(1 for ts_id in allowed_ts_ids if (prof_id, ts_id) in forbidden_set)
        fixed_allowed = fixed_map.get(prof_id)
        fixed_count = len(fixed_allowed) if fixed_allowed else 0
        locked_ts_part = f", locked_timeslot_id={int(locked_timeslot_id)}" if locked_timeslot_id else ""
        for room in room_candidates:
            for ts in timeslots:
                if ts.timeslot_id not in allowed_ts_ids:
                    continue
                # forbidden timeslots (HC13)
                if (prof_id, ts.timeslot_id) in forbidden_set:
                    continue
                pairs.append((room.room_id, ts.timeslot_id))

                # SC1: professor preferred timeslots
                preferred = preferred_map.get(prof_id)
                if preferred and ts.timeslot_id not in preferred:
                    penalty_nonpreferred[(off_id, meeting_type, room.room_id, ts.timeslot_id)] = 10

                # SC3: custodian availability (only when room has custodian)
                if room.custodian_id and room.custodian:
                    if ts.start_time < room.custodian.work_start_time or ts.end_time > room.custodian.work_end_time:
                        penalty_custodian[(off_id, meeting_type, room.room_id, ts.timeslot_id)] = 10

        # Defensive: if course had required timeslots that became infeasible due to professor constraints,
        # fall back to the course's allowed timeslots.
        if not pairs and required_ids and allowed_ids:
            pairs = []
            for room in room_candidates:
                for ts in timeslots:
                    if ts.timeslot_id not in allowed_ids:
                        continue
                    if (prof_id, ts.timeslot_id) in forbidden_set:
                        continue
                    pairs.append((room.room_id, ts.timeslot_id))

                    preferred = preferred_map.get(prof_id)
                    if preferred and ts.timeslot_id not in preferred:
                        penalty_nonpreferred[(off_id, meeting_type, room.room_id, ts.timeslot_id)] = 10

                    if room.custodian_id and room.custodian:
                        if ts.start_time < room.custodian.work_start_time or ts.end_time > room.custodian.work_end_time:
                            penalty_custodian[(off_id, meeting_type, room.room_id, ts.timeslot_id)] = 10

        if not pairs:
            solver_run.status = "failed"
            solver_run.error_message = (
                f"No feasible (room, timeslot) options for {_fmt_meeting_name(off, meeting_type)} after applying hard constraints.\n"
                f"Details: rooms={len(room_candidates)}, timeslots_total={total_timeslots}, timeslots_allowed_by_course={allowed_count}, "
                f"prof_fixed_timeslots={fixed_count}, forbidden_timeslots_within_allowed={forbidden_within_allowed}{locked_ts_part}."
            )
            db.commit()
            db.refresh(solver_run)
            return solver_run

        candidates[mk] = pairs

    # LP model: assign each meeting to exactly one (room, timeslot)
    model = lp.LpProblem("Scheduling_DB_LP", sense=lp.LpMinimize)
    x: dict[tuple[int, str, int, int], lp.LpVariable] = {}

    # Paired assignment variables: a single meeting can occupy two linked timeslots
    # (MW/TTh/FriSat) in the same room and same time range.
    y: dict[tuple[int, str, int, int, int], lp.LpVariable] = {}
    y_pattern: dict[tuple[int, str, int, int, int], str] = {}

    # Consecutive-slot assignment variables: a single meeting can occupy two adjacent
    # timeslots on the SAME day (used for 3-hour labs when timeslots are 1.5h blocks).
    z: dict[tuple[int, str, int, int, int], lp.LpVariable] = {}

    # Indexes to build constraints efficiently.
    meeting_x_vars: dict[tuple[int, str], list[lp.LpVariable]] = {}
    meeting_y_vars: dict[tuple[int, str], list[lp.LpVariable]] = {}
    meeting_z_vars: dict[tuple[int, str], list[lp.LpVariable]] = {}

    x_by_room_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
    y_by_room_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
    z_by_room_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
    x_by_prof_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
    y_by_prof_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
    z_by_prof_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
    x_by_section_ts: dict[tuple[str, int], list[lp.LpVariable]] = {}
    y_by_section_ts: dict[tuple[str, int], list[lp.LpVariable]] = {}
    z_by_section_ts: dict[tuple[str, int], list[lp.LpVariable]] = {}

    # Specialized indexes for lab-only adjacency constraints.
    x_lab_by_prof_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
    y_lab_by_prof_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
    z_lab_by_prof_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
    x_lab_by_section_ts: dict[tuple[str, int], list[lp.LpVariable]] = {}
    y_lab_by_section_ts: dict[tuple[str, int], list[lp.LpVariable]] = {}
    z_lab_by_section_ts: dict[tuple[str, int], list[lp.LpVariable]] = {}

    # Determine base timeslot length (hours). The timeslot grid in this repo is intended to be uniform.
    base_slot_hours = float(getattr(timeslots[0], "duration_hours", 0) or 1.5) if timeslots else 1.5

    # Meeting duration modeling:
    # - Lectures are modeled as single-slot meetings (pairing across days is a soft preference).
    # - Labs are modeled as either:
    #     * single-slot, OR
    #     * 2 consecutive slots on the SAME day
    #   depending on the required lab hours.
    #
    # Important: In this codebase, course.lab_hours can be inconsistent across seed data.
    # We therefore use a conservative rule:
    # - If lab_hours >= (2 * base_slot_hours) treat as 2-slot lab (e.g., 3.0h with 1.5h grid)
    # - Otherwise treat as 1-slot lab.
    meeting_needs_consecutive_double: dict[tuple[int, str], bool] = {}
    for mk in meeting_keys:
        if mk[1] != "lab":
            meeting_needs_consecutive_double[mk] = False
            continue

        off = offering_by_id.get(int(mk[0]))
        lab_hours = 0.0
        try:
            if off and off.course and getattr(off.course, "lab_hours", None) is not None:
                lab_hours = float(off.course.lab_hours or 0)
        except Exception:
            lab_hours = 0.0

        meeting_needs_consecutive_double[mk] = bool(lab_hours >= (2.0 * float(base_slot_hours) - 1e-6))

    adjacent_next: dict[int, int] = {int(a): int(b) for a, b in adjacent_pairs}

    def _dedupe_vars(vars_list: list[lp.LpVariable]) -> list[lp.LpVariable]:
        # Avoid counting a variable twice in the same constraint.
        return list(dict.fromkeys(vars_list))

    # Build pairing candidates per meeting based on existing single-slot candidates.
    # pair_candidates[(offering_id, meeting_type)] -> list[(room_id, ts1_id, ts2_id, pattern)]
    pair_candidates: dict[tuple[int, str], list[tuple[int, int, int, str]]] = {}
    for mk, pairs in candidates.items():
        # Pairing is intended for lectures (MW/TTh/FriSat). Labs should remain single-day.
        if mk[1] != "lecture":
            continue
        pair_set = set(pairs)
        for room_id, ts1_id in pairs:
            ts1 = timeslot_by_id.get(int(ts1_id))
            if not ts1:
                continue
            start_day = str(ts1.day_of_week)
            other_day = pair_start_to_other_day.get(start_day)
            if not other_day:
                continue
            ts2_id = timeslot_key_to_id.get((other_day, ts1.start_time, ts1.end_time))
            if not ts2_id:
                continue
            if (int(room_id), int(ts2_id)) not in pair_set:
                continue
            pattern = pair_pattern_by_start_day[start_day]
            pair_candidates.setdefault(mk, []).append((int(room_id), int(ts1_id), int(ts2_id), pattern))

    for (off_id, mtype), pairs in candidates.items():
        mk = (off_id, mtype)
        prof_id = int(meeting_professor.get(mk) or 0)
        section_id = str(meeting_section.get(mk) or "")
        # If this meeting needs a 2-slot block (3-hour lab), do not create standalone x-vars.
        if meeting_needs_consecutive_double.get(mk, False):
            continue
        for room_id, timeslot_id in pairs:
            key = (off_id, mtype, room_id, timeslot_id)
            var = lp.LpVariable(f"x_{off_id}_{mtype}_{room_id}_{timeslot_id}", cat=lp.LpBinary)
            x[key] = var
            meeting_x_vars.setdefault(mk, []).append(var)
            x_by_room_ts.setdefault((int(room_id), int(timeslot_id)), []).append(var)
            if prof_id:
                x_by_prof_ts.setdefault((prof_id, int(timeslot_id)), []).append(var)
            if section_id:
                x_by_section_ts.setdefault((section_id, int(timeslot_id)), []).append(var)
            if mtype == "lab":
                if prof_id:
                    x_lab_by_prof_ts.setdefault((prof_id, int(timeslot_id)), []).append(var)
                if section_id:
                    x_lab_by_section_ts.setdefault((section_id, int(timeslot_id)), []).append(var)

    for mk, pcands in pair_candidates.items():
        off_id, mtype = mk
        prof_id = int(meeting_professor.get(mk) or 0)
        section_id = str(meeting_section.get(mk) or "")
        for room_id, ts1_id, ts2_id, pattern in pcands:
            key = (off_id, mtype, int(room_id), int(ts1_id), int(ts2_id))
            var = lp.LpVariable(f"y_{off_id}_{mtype}_{room_id}_{ts1_id}_{ts2_id}", cat=lp.LpBinary)
            y[key] = var
            y_pattern[key] = str(pattern)
            meeting_y_vars.setdefault(mk, []).append(var)
            # Occupies both timeslots.
            y_by_room_ts.setdefault((int(room_id), int(ts1_id)), []).append(var)
            y_by_room_ts.setdefault((int(room_id), int(ts2_id)), []).append(var)
            if prof_id:
                y_by_prof_ts.setdefault((prof_id, int(ts1_id)), []).append(var)
                y_by_prof_ts.setdefault((prof_id, int(ts2_id)), []).append(var)
            if section_id:
                y_by_section_ts.setdefault((section_id, int(ts1_id)), []).append(var)
                y_by_section_ts.setdefault((section_id, int(ts2_id)), []).append(var)
            # (labs are excluded from pairing candidates)

    # Consecutive (same-day) double-slot candidates, used for 3-hour labs.
    for mk in meeting_keys:
        if not meeting_needs_consecutive_double.get(mk, False):
            continue
        off_id, mtype = mk
        off = offering_by_id.get(int(off_id))
        if not off:
            continue
        prof_id = int(meeting_professor.get(mk) or 0)
        section_id = str(meeting_section.get(mk) or "")
        allowed_pairs = candidates.get(mk, []) or []
        # Build set for quick membership (room, timeslot)
        allowed_set = {(int(rid), int(tid)) for rid, tid in allowed_pairs}
        # If we skipped creating standalone candidates earlier for labs, we still need domain info.
        if not allowed_set:
            # Reconstruct from the per-meeting candidates domain (room_candidates x allowed_ts_ids)
            # by reusing whatever was already in candidates when it was built. If it's empty,
            # fail early later.
            pass

        # We can build consecutive options from the allowed_set by checking adjacent next slot.
        for room_id, ts1_id in list(allowed_set):
            ts2_id = adjacent_next.get(int(ts1_id))
            if not ts2_id:
                continue
            if (int(room_id), int(ts2_id)) not in allowed_set:
                continue
            if prof_id and ((prof_id, int(ts2_id)) in forbidden_set):
                continue
            key = (int(off_id), str(mtype), int(room_id), int(ts1_id), int(ts2_id))
            var = lp.LpVariable(f"z_{off_id}_{mtype}_{room_id}_{ts1_id}_{ts2_id}", cat=lp.LpBinary)
            z[key] = var
            meeting_z_vars.setdefault(mk, []).append(var)
            # Occupies both timeslots.
            z_by_room_ts.setdefault((int(room_id), int(ts1_id)), []).append(var)
            z_by_room_ts.setdefault((int(room_id), int(ts2_id)), []).append(var)
            if prof_id:
                z_by_prof_ts.setdefault((prof_id, int(ts1_id)), []).append(var)
                z_by_prof_ts.setdefault((prof_id, int(ts2_id)), []).append(var)
            if section_id:
                z_by_section_ts.setdefault((section_id, int(ts1_id)), []).append(var)
                z_by_section_ts.setdefault((section_id, int(ts2_id)), []).append(var)
            if mtype == "lab":
                if prof_id:
                    z_lab_by_prof_ts.setdefault((prof_id, int(ts1_id)), []).append(var)
                    z_lab_by_prof_ts.setdefault((prof_id, int(ts2_id)), []).append(var)
                if section_id:
                    z_lab_by_section_ts.setdefault((section_id, int(ts1_id)), []).append(var)
                    z_lab_by_section_ts.setdefault((section_id, int(ts2_id)), []).append(var)

    # Each meeting scheduled exactly once.
    for mk in meeting_keys:
        vars_for_meeting = (meeting_x_vars.get(mk, []) or []) + (meeting_y_vars.get(mk, []) or []) + (meeting_z_vars.get(mk, []) or [])
        if not vars_for_meeting:
            solver_run.status = "failed"
            solver_run.error_message = f"No feasible assignment variables were generated for meeting {mk}."
            db.commit()
            db.refresh(solver_run)
            return solver_run
        model += lp.lpSum(vars_for_meeting) == 1

    # Room cannot host multiple offerings in overlapping timeslots
    for room in rooms:
        rid = int(room.room_id)
        for ts in timeslots:
            tid = int(ts.timeslot_id)
            vars_for_room_ts = (x_by_room_ts.get((rid, tid), []) or []) + (y_by_room_ts.get((rid, tid), []) or []) + (z_by_room_ts.get((rid, tid), []) or [])
            if vars_for_room_ts:
                model += lp.lpSum(vars_for_room_ts) <= 1
        for t1_id, t2_id in overlap_pairs:
            vars_for_room_overlap = (x_by_room_ts.get((rid, int(t1_id)), []) or []) + (x_by_room_ts.get((rid, int(t2_id)), []) or [])
            vars_for_room_overlap += (y_by_room_ts.get((rid, int(t1_id)), []) or []) + (y_by_room_ts.get((rid, int(t2_id)), []) or [])
            vars_for_room_overlap += (z_by_room_ts.get((rid, int(t1_id)), []) or []) + (z_by_room_ts.get((rid, int(t2_id)), []) or [])
            vars_for_room_overlap = _dedupe_vars(vars_for_room_overlap)
            if vars_for_room_overlap:
                model += lp.lpSum(vars_for_room_overlap) <= 1

    # Professor cannot teach multiple offerings in overlapping timeslots
    prof_ids = {int(pid) for pid in meeting_professor.values() if pid is not None}
    for prof_id in prof_ids:
        for ts in timeslots:
            tid = int(ts.timeslot_id)
            vars_for_prof_ts = (x_by_prof_ts.get((prof_id, tid), []) or []) + (y_by_prof_ts.get((prof_id, tid), []) or []) + (z_by_prof_ts.get((prof_id, tid), []) or [])
            if vars_for_prof_ts:
                model += lp.lpSum(vars_for_prof_ts) <= 1
        for t1_id, t2_id in overlap_pairs:
            vars_for_prof_overlap = (x_by_prof_ts.get((prof_id, int(t1_id)), []) or []) + (x_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
            vars_for_prof_overlap += (y_by_prof_ts.get((prof_id, int(t1_id)), []) or []) + (y_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
            vars_for_prof_overlap += (z_by_prof_ts.get((prof_id, int(t1_id)), []) or []) + (z_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
            vars_for_prof_overlap = _dedupe_vars(vars_for_prof_overlap)
            if vars_for_prof_overlap:
                model += lp.lpSum(vars_for_prof_overlap) <= 1

    # Section cannot have multiple offerings in overlapping timeslots
    sections = {str(s) for s in meeting_section.values() if str(s).strip()}
    for section_id in sections:
        sid = str(section_id)
        for ts in timeslots:
            tid = int(ts.timeslot_id)
            vars_for_section_ts = (x_by_section_ts.get((sid, tid), []) or [])
            vars_for_section_ts += (y_by_section_ts.get((sid, tid), []) or [])
            vars_for_section_ts += (z_by_section_ts.get((sid, tid), []) or [])
            if vars_for_section_ts:
                model += lp.lpSum(vars_for_section_ts) <= 1
        for t1_id, t2_id in overlap_pairs:
            vars_for_section_overlap = (x_by_section_ts.get((sid, int(t1_id)), []) or []) + (x_by_section_ts.get((sid, int(t2_id)), []) or [])
            vars_for_section_overlap += (y_by_section_ts.get((sid, int(t1_id)), []) or []) + (y_by_section_ts.get((sid, int(t2_id)), []) or [])
            vars_for_section_overlap += (z_by_section_ts.get((sid, int(t1_id)), []) or []) + (z_by_section_ts.get((sid, int(t2_id)), []) or [])
            vars_for_section_overlap = _dedupe_vars(vars_for_section_overlap)
            if vars_for_section_overlap:
                model += lp.lpSum(vars_for_section_overlap) <= 1

    # HC7: no three consecutive classes for a professor
    for prof_id in prof_ids:
        for t1_id, t2_id, t3_id in triplets:
            vars_for_prof_triplet = (x_by_prof_ts.get((prof_id, int(t1_id)), []) or [])
            vars_for_prof_triplet += (x_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
            vars_for_prof_triplet += (x_by_prof_ts.get((prof_id, int(t3_id)), []) or [])
            vars_for_prof_triplet += (y_by_prof_ts.get((prof_id, int(t1_id)), []) or [])
            vars_for_prof_triplet += (y_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
            vars_for_prof_triplet += (y_by_prof_ts.get((prof_id, int(t3_id)), []) or [])
            vars_for_prof_triplet += (z_by_prof_ts.get((prof_id, int(t1_id)), []) or [])
            vars_for_prof_triplet += (z_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
            vars_for_prof_triplet += (z_by_prof_ts.get((prof_id, int(t3_id)), []) or [])
            if vars_for_prof_triplet:
                model += lp.lpSum(vars_for_prof_triplet) <= 2

    # HC8: no three consecutive classes for a section
    for section_id in sections:
        for t1_id, t2_id, t3_id in triplets:
            sid = str(section_id)
            vars_for_section_triplet = (x_by_section_ts.get((sid, int(t1_id)), []) or [])
            vars_for_section_triplet += (x_by_section_ts.get((sid, int(t2_id)), []) or [])
            vars_for_section_triplet += (x_by_section_ts.get((sid, int(t3_id)), []) or [])
            vars_for_section_triplet += (y_by_section_ts.get((sid, int(t1_id)), []) or [])
            vars_for_section_triplet += (y_by_section_ts.get((sid, int(t2_id)), []) or [])
            vars_for_section_triplet += (y_by_section_ts.get((sid, int(t3_id)), []) or [])
            vars_for_section_triplet += (z_by_section_ts.get((sid, int(t1_id)), []) or [])
            vars_for_section_triplet += (z_by_section_ts.get((sid, int(t2_id)), []) or [])
            vars_for_section_triplet += (z_by_section_ts.get((sid, int(t3_id)), []) or [])
            if vars_for_section_triplet:
                model += lp.lpSum(vars_for_section_triplet) <= 2

    # HC9: no two consecutive lab meetings (professor + section)
    for prof_id in prof_ids:
        for t1_id, t2_id in adjacent_pairs:
            vars_for_lab_pair = (x_lab_by_prof_ts.get((prof_id, int(t1_id)), []) or [])
            vars_for_lab_pair += (x_lab_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
            vars_for_lab_pair += (y_lab_by_prof_ts.get((prof_id, int(t1_id)), []) or [])
            vars_for_lab_pair += (y_lab_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
            vars_for_lab_pair += (z_lab_by_prof_ts.get((prof_id, int(t1_id)), []) or [])
            vars_for_lab_pair += (z_lab_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
            vars_for_lab_pair = _dedupe_vars(vars_for_lab_pair)
            if vars_for_lab_pair:
                model += lp.lpSum(vars_for_lab_pair) <= 1

    for section_id in sections:
        for t1_id, t2_id in adjacent_pairs:
            sid = str(section_id)
            vars_for_lab_pair = (x_lab_by_section_ts.get((sid, int(t1_id)), []) or [])
            vars_for_lab_pair += (x_lab_by_section_ts.get((sid, int(t2_id)), []) or [])
            vars_for_lab_pair += (y_lab_by_section_ts.get((sid, int(t1_id)), []) or [])
            vars_for_lab_pair += (y_lab_by_section_ts.get((sid, int(t2_id)), []) or [])
            vars_for_lab_pair += (z_lab_by_section_ts.get((sid, int(t1_id)), []) or [])
            vars_for_lab_pair += (z_lab_by_section_ts.get((sid, int(t2_id)), []) or [])
            vars_for_lab_pair = _dedupe_vars(vars_for_lab_pair)
            if vars_for_lab_pair:
                model += lp.lpSum(vars_for_lab_pair) <= 1


    # Objective: minimize soft constraint penalties (SC1, SC3) and prefer paired days for lectures.
    soft_terms: list = []
    for key, var in x.items():
        soft_terms.append(int(penalty_nonpreferred.get(key, 0)) * var)
        soft_terms.append(int(penalty_custodian.get(key, 0)) * var)

    for (off_id, mtype, room_id, ts1_id, ts2_id), var in y.items():
        k1 = (off_id, mtype, room_id, ts1_id)
        k2 = (off_id, mtype, room_id, ts2_id)
        soft_terms.append(int(penalty_nonpreferred.get(k1, 0) + penalty_nonpreferred.get(k2, 0)) * var)
        soft_terms.append(int(penalty_custodian.get(k1, 0) + penalty_custodian.get(k2, 0)) * var)

    # Pairing preference: penalize standalone lecture assignments when a paired option exists.
    PAIRING_STANDALONE_PENALTY = 2
    for mk, pcands in pair_candidates.items():
        off_id, mtype = mk
        if mtype != "lecture":
            continue
        if not pcands:
            continue
        for var in meeting_x_vars.get(mk, []) or []:
            soft_terms.append(int(PAIRING_STANDALONE_PENALTY) * var)


    model += lp.lpSum(soft_terms) if soft_terms else 0

    try:
        solver = lp.PULP_CBC_CMD(msg=False, timeLimit=float(time_limit_seconds))
        status = model.solve(solver)
    except Exception as e:
        solver_run.status = "failed"
        solver_run.error_message = f"LP solve failed to run: {e}"
        db.commit()
        db.refresh(solver_run)
        return solver_run

    if lp.LpStatus[status] not in ("Optimal", "Feasible"):
        solver_run.status = "failed"
        solver_run.error_message = (
            f"No feasible schedule found (status={lp.LpStatus[status]}).\n"
            "All meetings had at least one option, so infeasibility is caused by global conflicts "
            "(e.g., room/professor overlap constraints and consecutive-class constraints).\n"
            + _constrained_meetings_summary(limit=10)
            + "\n\n"
            + _diagnose_infeasibility(limit=10)
        )
        db.commit()
        db.refresh(solver_run)
        return solver_run

    # Persist schedules
    try:
        offering_by_id = {o.offering_id: o for o in offerings}
        created = []
        for (off_id, mtype, room_id, timeslot_id), var in x.items():
            if var.value() == 1:
                ts = next((t for t in timeslots if t.timeslot_id == timeslot_id), None)
                if not ts:
                    continue
                off_obj = offering_by_id.get(off_id)
                schedule = models.GeneratedSchedule(
                    offering_id=off_id,
                    room_id=room_id,
                    day_of_week=ts.day_of_week,
                    start_time=ts.start_time,
                    end_time=ts.end_time,
                    timeslot_id=ts.timeslot_id,
                    meeting_type=mtype,
                    meeting_pattern=(
                        getattr(off_obj, "lecture_pattern", None)
                        if (off_obj is not None and mtype == "lecture")
                        else getattr(off_obj, "lab_pattern", None)
                        if (off_obj is not None and mtype == "lab")
                        else None
                    ),
                    meeting_instance=1,
                    schedule_source="automated",
                    solver_run_id=solver_run.solver_run_id,
                )
                db.add(schedule)
                created.append(schedule)

        for (off_id, mtype, room_id, ts1_id, ts2_id), var in y.items():
            if var.value() == 1:
                ts1 = timeslot_by_id.get(int(ts1_id))
                ts2 = timeslot_by_id.get(int(ts2_id))
                if not ts1 or not ts2:
                    continue
                pattern = y_pattern.get((off_id, mtype, room_id, ts1_id, ts2_id))
                off_obj = offering_by_id.get(off_id)

                schedule1 = models.GeneratedSchedule(
                    offering_id=off_id,
                    room_id=room_id,
                    day_of_week=ts1.day_of_week,
                    start_time=ts1.start_time,
                    end_time=ts1.end_time,
                    timeslot_id=ts1.timeslot_id,
                    meeting_type=mtype,
                    meeting_pattern=pattern,
                    meeting_instance=1,
                    schedule_source="automated",
                    solver_run_id=solver_run.solver_run_id,
                )
                schedule2 = models.GeneratedSchedule(
                    offering_id=off_id,
                    room_id=room_id,
                    day_of_week=ts2.day_of_week,
                    start_time=ts2.start_time,
                    end_time=ts2.end_time,
                    timeslot_id=ts2.timeslot_id,
                    meeting_type=mtype,
                    meeting_pattern=pattern,
                    meeting_instance=2,
                    schedule_source="automated",
                    solver_run_id=solver_run.solver_run_id,
                )

                # If offerings already have explicit patterns, keep them for standalone entries only.
                # For paired assignments we always set meeting_pattern to the chosen pair label.
                _ = off_obj

                db.add(schedule1)
                db.add(schedule2)
                created.append(schedule1)
                created.append(schedule2)

        for (off_id, mtype, room_id, ts1_id, ts2_id), var in z.items():
            if var.value() == 1:
                ts1 = timeslot_by_id.get(int(ts1_id))
                ts2 = timeslot_by_id.get(int(ts2_id))
                if not ts1 or not ts2:
                    continue
                # Same-day consecutive block
                schedule = models.GeneratedSchedule(
                    offering_id=off_id,
                    room_id=room_id,
                    day_of_week=ts1.day_of_week,
                    start_time=ts1.start_time,
                    end_time=ts2.end_time,
                    timeslot_id=ts1.timeslot_id,
                    meeting_type=mtype,
                    meeting_pattern=(
                        getattr(offering_by_id.get(off_id), "lab_pattern", None)
                        if mtype == "lab"
                        else getattr(offering_by_id.get(off_id), "lecture_pattern", None)
                    ),
                    meeting_instance=1,
                    schedule_source="automated",
                    solver_run_id=solver_run.solver_run_id,
                )
                db.add(schedule)
                created.append(schedule)

        db.commit()

        # Validate and record violations
        validator = ScheduleValidator(db)
        total_violations = 0
        total_penalty = 0

        for sched in created:
            val = validator.validate_schedule_entry(
                sched.offering_id,
                sched.room_id,
                sched.day_of_week,
                sched.start_time,
                sched.end_time,
                sched.timeslot_id,
                sched.meeting_type,
                solver_run_id=solver_run.solver_run_id,
                exclude_schedule_id=sched.schedule_id,
            )
            for v in val.get("violations", []):
                rule_code = v.get("rule_code") if isinstance(v, dict) else None
                message = v.get("message") if isinstance(v, dict) else str(v)
                if not rule_code:
                    continue
                rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rule_code).first()
                if not rule:
                    continue
                db.add(models.ScheduleViolation(schedule_id=sched.schedule_id, rule_id=rule.rule_id, violation_details=message))
                total_violations += 1
                total_penalty += int(rule.penalty_points or 0)

            for w in val.get("warnings", []):
                rule_code = w.get("rule_code") if isinstance(w, dict) else None
                message = w.get("message") if isinstance(w, dict) else str(w)
                if not rule_code:
                    continue
                rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rule_code).first()
                if not rule:
                    continue
                db.add(models.ScheduleViolation(schedule_id=sched.schedule_id, rule_id=rule.rule_id, violation_details=message))
                total_violations += 1
                total_penalty += int(rule.penalty_points or 0)

        # Run-level constraints (HC7/HC8/HC9/SC2)
        run_level = validator.validate_run_constraints(solver_run.solver_run_id)
        for rec in run_level:
            schedule_id = int(rec.get("schedule_id"))
            rule_code = str(rec.get("rule_code"))
            message = str(rec.get("message"))
            rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rule_code).first()
            if not rule:
                continue
            db.add(models.ScheduleViolation(schedule_id=schedule_id, rule_id=rule.rule_id, violation_details=message))
            total_violations += 1
            total_penalty += int(rule.penalty_points or 0)

        db.commit()

        # If any HARD violations exist, treat the run as invalid and do not keep the produced schedules.
        hard_count = (
            db.query(models.ScheduleViolation)
            .join(models.ViolationRule, models.ScheduleViolation.rule_id == models.ViolationRule.rule_id)
            .join(models.GeneratedSchedule, models.ScheduleViolation.schedule_id == models.GeneratedSchedule.schedule_id)
            .filter(
                models.GeneratedSchedule.solver_run_id == solver_run.solver_run_id,
                models.ViolationRule.constraint_type == "hard",
            )
            .count()
        )

        duration = _time.time() - start
        solver_run.solver_time_seconds = round(duration, 2)
        solver_run.total_violations = total_violations
        solver_run.total_penalty_points = total_penalty

        if hard_count > 0:
            hard_summary = _summarize_hard_violations_for_run(db, solver_run.solver_run_id)
            db.query(models.GeneratedSchedule).filter(models.GeneratedSchedule.solver_run_id == solver_run.solver_run_id).delete(synchronize_session=False)
            solver_run.status = "failed"
            solver_run.error_message = (
                f"Invalid schedule: {hard_count} hard constraint violation(s) detected. Schedules were discarded."
                + ("\n" + hard_summary if hard_summary else "")
            )
            db.commit()
            db.refresh(solver_run)
            return solver_run

        solver_run.status = "completed"
        db.commit()
        db.refresh(solver_run)
        return solver_run
    except Exception as e:
        try:
            db.rollback()
        except Exception:
            pass
        solver_run.status = "failed"
        solver_run.error_message = f"Failed to persist LP schedules: {e}"
        db.commit()
        db.refresh(solver_run)
        return solver_run


def _run_asp_solver_from_db(
    db: Session,
    *,
    academic_year: int,
    semester: int,
    solver_run: models.SolverRun,
    time_limit_seconds: int = 60,
) -> models.SolverRun:
    import time as _time

    start = _time.time()

    def _abort_if_cancelled() -> bool:
        try:
            fresh = db.query(models.SolverRun.status).filter(models.SolverRun.solver_run_id == solver_run.solver_run_id).first()
            if not fresh:
                return False
            if fresh[0] != "running":
                # Another request (cancel/delete) has changed the status.
                return True
        except Exception:
            # If we can't check, don't abort silently.
            return False
        return False

    try:
        import clingo  # type: ignore
    except Exception as e:
        solver_run.status = "failed"
        solver_run.error_message = f"Missing dependency 'clingo' in the backend environment: {e}"
        db.commit()
        db.refresh(solver_run)
        return solver_run

    if _abort_if_cancelled():
        return solver_run

    offerings = _query_offerings_for_term(db, academic_year=academic_year, semester=semester)
    # Defensive: make sure oversize offerings are split even if caller didn't run the
    # preflight auto-repair step (or if new offerings were inserted since).
    created_sections = _auto_fix_expected_and_split_oversize_offerings(db, offerings=offerings)
    if created_sections:
        offerings = _query_offerings_for_term(db, academic_year=academic_year, semester=semester)
    if not offerings:
        solver_run.status = "failed"
        solver_run.error_message = "No course offerings found for this academic year/semester"
        db.commit()
        db.refresh(solver_run)
        return solver_run

    if _abort_if_cancelled():
        return solver_run

    rooms = db.query(models.Room).all()
    timeslots = db.query(models.Timeslot).filter(models.Timeslot.is_blocked == False).all()  # noqa: E712
    if not rooms or not timeslots:
        solver_run.status = "failed"
        solver_run.error_message = "Missing rooms or available timeslots to schedule."
        db.commit()
        db.refresh(solver_run)
        return solver_run

    if _abort_if_cancelled():
        return solver_run

    overlap_pairs = _build_overlapping_timeslot_pairs(timeslots)
    adjacent_pairs = _build_adjacent_timeslot_pairs(timeslots)
    triplets = _build_consecutive_triplets(timeslots)

    course_ids = {o.course_id for o in offerings}
    professor_ids = {o.professor_id for o in offerings if o.professor_id is not None}

    course_timeslots = db.query(models.CourseTimeslot).filter(models.CourseTimeslot.course_id.in_(course_ids)).all()
    course_ts_map: dict[tuple[int, str], list[models.CourseTimeslot]] = {}
    for row in course_timeslots:
        course_ts_map.setdefault((row.course_id, str(row.meeting_type)), []).append(row)

    prof_ts = db.query(models.ProfessorTimeslot).filter(models.ProfessorTimeslot.professor_id.in_(professor_ids)).all()
    forbidden_set = {(pt.professor_id, pt.timeslot_id) for pt in prof_ts if pt.constraint_type == "forbidden"}
    fixed_map: dict[int, set[int]] = {}
    preferred_map: dict[int, set[int]] = {}
    for pt in prof_ts:
        if pt.constraint_type == "preferred":
            preferred_map.setdefault(pt.professor_id, set()).add(pt.timeslot_id)
        elif pt.constraint_type == "fixed":
            fixed_map.setdefault(pt.professor_id, set()).add(pt.timeslot_id)

    # Section mapping for HC8/HC9 (section-level consecutive rules)
    section_to_key: dict[str, int] = {}
    next_section_key = 1

    facts: list[str] = []
    meeting_keys: list[tuple[int, str]] = []

    base_slot_hours = float(getattr(timeslots[0], "duration_hours", 0) or 1.5) if timeslots else 1.5

    for off in offerings:
        if not off.course:
            continue

        # ASP facts must not contain Python None (clingo treats leading-uppercase tokens as variables).
        # When professor_id is missing, use a deterministic per-offering placeholder so professor
        # overlap constraints don't incorrectly bind unrelated offerings together.
        prof_key = int(off.professor_id) if off.professor_id is not None else (1_000_000 + int(off.offering_id))

        students = int(getattr(off, "expected_student_count", 0) or 0)
        section_id = str(getattr(off, "section_id", "") or "").strip().upper()
        if section_id not in section_to_key:
            section_to_key[section_id] = next_section_key
            next_section_key += 1
        section_key = section_to_key[section_id]

        # Model lecture + lab meetings separately
        lecture_hours = int(getattr(off.course, "lecture_hours", 0) or 0)
        lab_hours = int(getattr(off.course, "lab_hours", 0) or 0)

        if lecture_hours > 0:
            meeting_keys.append((off.offering_id, "lecture"))
            facts.append(f"meeting({off.offering_id},lecture,{prof_key},{students},{section_key},0).")

            if getattr(off, "locked_lecture_room_id", None):
                facts.append(f"locked_room({off.offering_id},lecture,{int(off.locked_lecture_room_id)}).")
            if getattr(off, "locked_lecture_timeslot_id", None):
                facts.append(f"locked_ts({off.offering_id},lecture,{int(off.locked_lecture_timeslot_id)}).")

        if lab_hours > 0:
            meeting_keys.append((off.offering_id, "lab"))
            facts.append(f"meeting({off.offering_id},lab,{prof_key},{students},{section_key},0).")

            # Lab duration model: 1 slot by default, 2 consecutive slots when lab_hours requires ~3h.
            # (Rule: lab_hours >= 2 * base_slot_hours => 2-slot lab.)
            lab_slots = 1
            try:
                lab_slots = 2 if float(lab_hours) >= (2.0 * float(base_slot_hours) - 1e-6) else 1
            except Exception:
                lab_slots = 1
            facts.append(f"lab_slots({off.offering_id},{lab_slots}).")

            if getattr(off, "locked_lab_room_id", None):
                facts.append(f"locked_room({off.offering_id},lab,{int(off.locked_lab_room_id)}).")
            if getattr(off, "locked_lab_timeslot_id", None):
                facts.append(f"locked_ts({off.offering_id},lab,{int(off.locked_lab_timeslot_id)}).")

        if lecture_hours == 0 and lab_hours == 0:
            meeting_keys.append((off.offering_id, "lecture"))
            facts.append(f"meeting({off.offering_id},lecture,{prof_key},{students},{section_key},0).")

            if getattr(off, "locked_lecture_room_id", None):
                facts.append(f"locked_room({off.offering_id},lecture,{int(off.locked_lecture_room_id)}).")
            if getattr(off, "locked_lecture_timeslot_id", None):
                facts.append(f"locked_ts({off.offering_id},lecture,{int(off.locked_lecture_timeslot_id)}).")

        # Course-timeslot restrictions (HC16)
        for mtype in ("lecture", "lab"):
            ts_rows = course_ts_map.get((off.course_id, mtype), [])
            if not ts_rows:
                continue
            required_ids = {r.timeslot_id for r in ts_rows if r.is_required}
            allowed_ids = required_ids if required_ids else {r.timeslot_id for r in ts_rows}
            for ts_id in allowed_ids:
                facts.append(f"allowed_ts({off.offering_id},{mtype},{ts_id}).")

    for room in rooms:
        has_cust = 1 if room.custodian_id else 0
        cust_st = 0
        cust_et = 24 * 60
        if room.custodian_id and room.custodian:
            cust_st = int(room.custodian.work_start_time.hour) * 60 + int(room.custodian.work_start_time.minute)
            cust_et = int(room.custodian.work_end_time.hour) * 60 + int(room.custodian.work_end_time.minute)
        facts.append(f"room({room.room_id},{int(room.capacity or 0)},{1 if bool(room.is_lab) else 0},{has_cust},{cust_st},{cust_et}).")

    for ts in timeslots:
        st = int(ts.start_time.hour) * 60 + int(ts.start_time.minute)
        et = int(ts.end_time.hour) * 60 + int(ts.end_time.minute)
        dur = int(round(float(ts.duration_hours) * 60))
        day = str(ts.day_of_week)
        facts.append(f'ts({ts.timeslot_id},"{day}",{st},{et},{dur}).')

    for t1_id, t2_id in overlap_pairs:
        facts.append(f"overlap({t1_id},{t2_id}).")
        facts.append(f"overlap({t2_id},{t1_id}).")

    for t1_id, t2_id in adjacent_pairs:
        facts.append(f"adj({t1_id},{t2_id}).")

    for t1_id, t2_id, t3_id in triplets:
        facts.append(f"triple({t1_id},{t2_id},{t3_id}).")

    for prof_id, ts_id in forbidden_set:
        facts.append(f"forbidden({prof_id},{ts_id}).")

    for prof_id, fixed_ids in fixed_map.items():
        for ts_id in fixed_ids:
            facts.append(f"fixed({prof_id},{ts_id}).")

    for prof_id, prefs in preferred_map.items():
        for ts_id in prefs:
            facts.append(f"pref({prof_id},{ts_id}).")

    if _abort_if_cancelled():
        return solver_run

    program = "\n".join(
        facts
        + [
            # ---------------------------------------------------------
            # Domain Pre-calculation (Optimization)
            # ---------------------------------------------------------
            
            # 1. Valid Rooms
            # Base rule: any room is potentially valid
            "pot_room(O,M,R) :- meeting(O,M,_,_,_,_), room(R,_,_,_,_,_).",
            
            # Filter by capacity (HC4)
            "invalid_room(O,M,R) :- meeting(O,M,_,S,_,_), room(R,C,_,_,_,_), S > C.",
            
            # Filter by lab requirement (HC5)
            "invalid_room(O,M,R) :- pot_room(O,M,R), M=lab, room(R,_,0,_,_,_).",
            
            # Filter by locked room (HC15)
            "invalid_room(O,M,R) :- locked_room(O,M,RL), room(R,_,_,_,_,_), R != RL.",
            
            "valid_room(O,M,R) :- pot_room(O,M,R), not invalid_room(O,M,R).",

            # 2. Valid Timeslots
            # Base rule: any timeslot is potentially valid
            "pot_time(O,M,T) :- meeting(O,M,_,_,_,_), ts(T,_,_,_,_).",
            
            # Filter by forbidden professor timeslots (HC13)
            "invalid_time(O,M,T) :- meeting(O,M,P,_,_,_), forbidden(P,T).",
            
            # Filter by fixed professor availability (HC13)
            "has_fixed(P) :- fixed(P,_).",
            "invalid_time(O,M,T) :- pot_time(O,M,T), meeting(O,M,P,_,_,_), has_fixed(P), not fixed(P,T).",
            
            # Filter by course-timeslot restrictions (HC16)
            "has_allowed(O,M) :- allowed_ts(O,M,_).",
            "invalid_time(O,M,T) :- has_allowed(O,M), ts(T,_,_,_,_), not allowed_ts(O,M,T).",
            
            # Filter by locked timeslot (HC16)
            "invalid_time(O,M,T) :- locked_ts(O,M,TL), ts(T,_,_,_,_), T != TL.",
            
            "valid_time(O,M,T) :- pot_time(O,M,T), not invalid_time(O,M,T).",

            # ---------------------------------------------------------
            # Day Pairing (Soft Preference)
            # ---------------------------------------------------------
            # Prefer lectures to be scheduled in day pairs with the same time range:
            # MW / TTh / FriSat. Standalone is always allowed.
            'pair_ts(T1,T2,"MW") :- ts(T1,"Monday",ST,ET,_), ts(T2,"Wednesday",ST,ET,_).',
            'pair_ts(T1,T2,"TTh") :- ts(T1,"Tuesday",ST,ET,_), ts(T2,"Thursday",ST,ET,_).',
            'pair_ts(T1,T2,"FriSat") :- ts(T1,"Friday",ST,ET,_), ts(T2,"Saturday",ST,ET,_).',

            # Candidate paired placements for lectures only.
            "pair_cand(O,lecture,T1,T2,R,P) :- meeting(O,lecture,_,_,_,_), valid_room(O,lecture,R), valid_time(O,lecture,T1), valid_time(O,lecture,T2), pair_ts(T1,T2,P).",
            "pair_possible(O) :- pair_cand(O,lecture,_,_,_,_).",

            # ---------------------------------------------------------
            # Generator
            # ---------------------------------------------------------
            # Choose either a standalone placement (single day) OR a paired placement (two days).
            "1 { choose_single(O,lecture,T,R) : valid_room(O,lecture,R), valid_time(O,lecture,T); choose_pair(O,lecture,T1,T2,R,P) : pair_cand(O,lecture,T1,T2,R,P) } 1 :- meeting(O,lecture,_,_,_,_).",

            # Labs: either single-slot or 2 consecutive slots on the same day (depending on lab_slots/2).
            "lab_slots(O,1) :- meeting(O,lab,_,_,_,_), not lab_slots(O,_).",
            "1 { choose_single(O,lab,T,R) : valid_room(O,lab,R), valid_time(O,lab,T) } 1 :- meeting(O,lab,_,_,_,_), lab_slots(O,1).",
            "lab2_cand(O,lab,T1,T2,R) :- meeting(O,lab,_,_,_,_), lab_slots(O,2), valid_room(O,lab,R), valid_time(O,lab,T1), valid_time(O,lab,T2), adj(T1,T2).",
            "1 { choose_lab2(O,lab,T1,T2,R) : lab2_cand(O,lab,T1,T2,R) } 1 :- meeting(O,lab,_,_,_,_), lab_slots(O,2).",

            # Derive occupied timeslots as assign/4 atoms so existing constraints remain valid.
            "assign(O,M,T,R) :- choose_single(O,M,T,R).",
            "assign(O,lecture,T1,R) :- choose_pair(O,lecture,T1,T2,R,_).",
            "assign(O,lecture,T2,R) :- choose_pair(O,lecture,T1,T2,R,_).",
            "assign(O,lab,T1,R) :- choose_lab2(O,lab,T1,T2,R).",
            "assign(O,lab,T2,R) :- choose_lab2(O,lab,T1,T2,R).",
            
            # ---------------------------------------------------------
            # Constraints
            # ---------------------------------------------------------
            
            # Room/professor overlap conflicts (HC2/HC3)
            # Optimization: Break symmetry using O1 < O2 or (O1=O2, M1 < M2) to avoid checking pairs twice.
            
            # 1. Same room, same timeslot
            ":- assign(O1,M1,T,R), assign(O2,M2,T,R), O1 < O2.",
            ":- assign(O,M1,T,R), assign(O,M2,T,R), M1 < M2.",
            
            # 2. Same room, overlapping timeslots
            ":- assign(O1,M1,T1,R), assign(O2,M2,T2,R), overlap(T1,T2), O1 < O2.",
            ":- assign(O,M1,T1,R), assign(O,M2,T2,R), overlap(T1,T2), M1 < M2.",
            
            # 3. Same professor, same timeslot (impossible if O1 < O2 implies different meetings)
            ":- meeting(O1,M1,P,_,_,_), meeting(O2,M2,P,_,_,_), assign(O1,M1,T,_), assign(O2,M2,T,_), O1 < O2.",
            ":- meeting(O,M1,P,_,_,_), meeting(O,M2,P,_,_,_), assign(O,M1,T,_), assign(O,M2,T,_), M1 < M2.",
            
            # 4. Same professor, overlapping timeslots
            ":- meeting(O1,M1,P,_,_,_), meeting(O2,M2,P,_,_,_), assign(O1,M1,T1,_), assign(O2,M2,T2,_), overlap(T1,T2), O1 < O2.",
            ":- meeting(O,M1,P,_,_,_), meeting(O,M2,P,_,_,_), assign(O,M1,T1,_), assign(O,M2,T2,_), overlap(T1,T2), M1 < M2.",

            # 5. Same section, same timeslot (HC18)
            ":- meeting(O1,M1,_,_,S,_), meeting(O2,M2,_,_,S,_), assign(O1,M1,T,_), assign(O2,M2,T,_), O1 < O2.",
            ":- meeting(O,M1,_,_,S,_), meeting(O,M2,_,_,S,_), assign(O,M1,T,_), assign(O,M2,T,_), M1 < M2.",

            # 6. Same section, overlapping timeslots (HC18)
            ":- meeting(O1,M1,_,_,S,_), meeting(O2,M2,_,_,S,_), assign(O1,M1,T1,_), assign(O2,M2,T2,_), overlap(T1,T2), O1 < O2.",
            ":- meeting(O,M1,_,_,S,_), meeting(O,M2,_,_,S,_), assign(O,M1,T1,_), assign(O,M2,T2,_), overlap(T1,T2), M1 < M2.",
            
            # NOTE: HC4, HC5, HC13, HC15, HC16 are now enforced implicitly by the generator domain.
            
            # HC7: no three consecutive classes for professor
            ":- triple(T1,T2,T3), assign(O1,M1,T1,_), assign(O2,M2,T2,_), assign(O3,M3,T3,_), meeting(O1,M1,P,_,_,_), meeting(O2,M2,P,_,_,_), meeting(O3,M3,P,_,_,_).",
            # HC8: no three consecutive classes for section
            ":- triple(T1,T2,T3), assign(O1,M1,T1,_), assign(O2,M2,T2,_), assign(O3,M3,T3,_), meeting(O1,M1,_,_,S,_), meeting(O2,M2,_,_,S,_), meeting(O3,M3,_,_,S,_).",
            # HC9: no two consecutive labs (professor + section)
            # NOTE: labs may occupy two adjacent timeslots when lab_slots(O,2). Do NOT forbid the
            # adjacency inside the same lab block; only forbid adjacency between DIFFERENT lab meetings.
            ":- adj(T1,T2), assign(O1,lab,T1,_), assign(O2,lab,T2,_), meeting(O1,lab,P,_,_,_), meeting(O2,lab,P,_,_,_), O1 != O2.",
            ":- adj(T1,T2), assign(O1,lab,T1,_), assign(O2,lab,T2,_), meeting(O1,lab,_,_,S,_), meeting(O2,lab,_,_,S,_), O1 != O2.",

            # SC1: professor preferred timeslots
            ":~ assign(O,M,T,_), meeting(O,M,P,_,_,_), pref(P,_), not pref(P,T). [10@1,O,M,T]",
            # SC3: custodian availability (only when room has custodian)
            "cust_bad(R,T) :- room(R,_,_,1,CS,CE), ts(T,_,ST,ET,_), ST < CS.",
            "cust_bad(R,T) :- room(R,_,_,1,CS,CE), ts(T,_,ST,ET,_), ET > CE.",
            ":~ assign(_,_,T,R), cust_bad(R,T). [10@1,R,T]",

            # Pairing preference: if a lecture has any valid paired option, penalize choosing standalone.
            ":~ choose_single(O,lecture,_,_), pair_possible(O). [2@1,O]",
            "#show assign/4.",
        ]
    )

    # Prevent ASP runs from hanging indefinitely.
    # Libclingo async solving can still hang in some environments (especially during grounding).
    # Use the clingo CLI via subprocess with a hard timeout, and parse JSON output.
    import json as _json
    import re as _re
    import subprocess as _subprocess
    import sys as _sys

    if _abort_if_cancelled():
        return solver_run

    model_atoms: list[tuple[int, str, int, int]] = []

    try:
        completed = _subprocess.run(
            # Soft constraints (SC1/SC3 + pairing preference) are modeled as weak constraints.
            # Use clingo optimization to get an optimal model.
            [_sys.executable, "-m", "clingo", "--warn=none", "--outf=2", "--opt-mode=opt", "-"],
            input=program,
            text=True,
            capture_output=True,
            timeout=float(time_limit_seconds),
        )
    except _subprocess.TimeoutExpired:
        solver_run.status = "failed"
        solver_run.error_message = f"ASP solver exceeded time limit of {int(time_limit_seconds)} seconds."
        db.commit()
        db.refresh(solver_run)
        return solver_run
    except Exception as e:
        solver_run.status = "failed"
        solver_run.error_message = f"ASP solver execution failed: {e}"
        db.commit()
        db.refresh(solver_run)
        return solver_run

    stdout_preview = (completed.stdout or "").strip()
    stderr_preview = (completed.stderr or "").strip()
    if len(stdout_preview) > 800:
        stdout_preview = stdout_preview[:800] + "..."
    if len(stderr_preview) > 800:
        stderr_preview = stderr_preview[:800] + "..."

    # If clingo returns a non-zero code, treat it as an execution failure (not UNSAT).
    # Otherwise an empty/partial stdout can be misinterpreted as "no model".
    if completed.returncode not in (0, None):
        solver_run.status = "failed"
        solver_run.error_message = (
            f"ASP solver (clingo) exited with code {int(completed.returncode)}."
            + (f"\nclingo stderr: {stderr_preview}" if stderr_preview else "")
            + (f"\nclingo stdout: {stdout_preview}" if (stdout_preview and not stderr_preview) else "")
        )
        db.commit()
        db.refresh(solver_run)
        return solver_run

    # clingo with --outf=2 should always produce JSON on stdout.
    # If stdout is empty with a zero return code, treat it as an execution failure and surface stderr.
    if not stdout_preview:
        solver_run.status = "failed"
        solver_run.error_message = (
            "ASP solver (clingo) produced no stdout output."
            + (f"\nclingo returncode: {int(completed.returncode)}" if completed.returncode is not None else "")
            + (f"\nclingo stderr: {stderr_preview}" if stderr_preview else "")
        )
        db.commit()
        db.refresh(solver_run)
        return solver_run

    try:
        data = _json.loads(completed.stdout or "{}")
        clingo_result = str(data.get("Result") or "").strip()
        calls = data.get("Call") or []
        witnesses = []
        if calls and isinstance(calls[0], dict):
            witnesses = calls[0].get("Witnesses") or []

        # When optimizing, clingo may output multiple improving models.
        # The last witness is the best/optimal model for the current opt-mode.
        if witnesses and isinstance(witnesses[-1], dict):
            atoms = witnesses[-1].get("Value") or []
            pat = _re.compile(r"^assign\((\d+),(lecture|lab),(\d+),(\d+)\)$")
            for a in atoms:
                m = pat.match(str(a))
                if not m:
                    continue
                model_atoms.append((int(m.group(1)), str(m.group(2)), int(m.group(3)), int(m.group(4))))
    except Exception as e:
        stderr_preview = (completed.stderr or "").strip()
        if len(stderr_preview) > 500:
            stderr_preview = stderr_preview[:500] + "..."
        solver_run.status = "failed"
        solver_run.error_message = f"ASP solver produced unparseable output: {e}" + (f"\nclingo stderr: {stderr_preview}" if stderr_preview else "")
        db.commit()
        db.refresh(solver_run)
        return solver_run

    if not model_atoms:
        solver_run.status = "failed"
        # Provide a human-readable hint by ranking meetings by restriction tightness.
        offering_by_id: dict[int, models.CourseOffering] = {o.offering_id: o for o in offerings}
        meeting_candidates: dict[tuple[int, str], int] = {}

        for (off_id, mtype) in meeting_keys:
            off = offering_by_id.get(off_id)
            if not off or not off.course:
                continue

            students = int(getattr(off, "expected_student_count", 0) or 0)
            prof_id = off.professor_id

            # Allowed timeslots from course constraints (HC16)
            ts_rows = course_ts_map.get((off.course_id, mtype), [])
            if not ts_rows:
                allowed_ts_ids = {t.timeslot_id for t in timeslots}
            else:
                required_ids = {int(r.timeslot_id) for r in ts_rows if bool(r.is_required)}
                allowed_ids = {int(r.timeslot_id) for r in ts_rows}
                allowed_ts_ids = required_ids if required_ids else allowed_ids

            # Fixed availability (treated as HC13)
            fixed_allowed = fixed_map.get(prof_id) if prof_id is not None else None
            if fixed_allowed:
                allowed_ts_ids = allowed_ts_ids.intersection(fixed_allowed)

            # Offering-level locked timeslot
            locked_ts = None
            if mtype == "lecture":
                locked_ts = getattr(off, "locked_lecture_timeslot_id", None)
            elif mtype == "lab":
                locked_ts = getattr(off, "locked_lab_timeslot_id", None)
            if locked_ts:
                allowed_ts_ids = allowed_ts_ids.intersection({int(locked_ts)})

            # Candidate rooms by type/capacity and offering-level locked room
            locked_room = None
            if mtype == "lecture":
                locked_room = getattr(off, "locked_lecture_room_id", None)
            elif mtype == "lab":
                locked_room = getattr(off, "locked_lab_room_id", None)

            candidate_rooms = []
            for r in rooms:
                if locked_room and r.room_id != int(locked_room):
                    continue
                if mtype == "lab" and not bool(r.is_lab):
                    continue
                if students and int(r.capacity or 0) < students:
                    continue
                candidate_rooms.append(r)

            # Forbidden timeslots
            feasible_ts_ids = []
            for ts_id in allowed_ts_ids:
                if prof_id is not None and (prof_id, int(ts_id)) in forbidden_set:
                    continue
                feasible_ts_ids.append(int(ts_id))

            meeting_candidates[(off_id, mtype)] = len(candidate_rooms) * len(feasible_ts_ids)

        constrained = sorted(meeting_candidates.items(), key=lambda kv: kv[1])[:10]
        details = ""
        if constrained:
            lines = ["Most constrained meetings (fewest options):"]
            for (off_id, mtype), n in constrained:
                off = offering_by_id.get(off_id)
                lines.append(f"- {_fmt_meeting_name(off, mtype)}: {int(n)} option(s)")
            details = "\n" + "\n".join(lines)

        # Additional necessary-condition diagnostics for consecutive constraints (mirrors LP heuristics).
        def _day_chains(day_ts: list[models.Timeslot]) -> list[int]:
            if not day_ts:
                return []
            ordered = sorted(day_ts, key=lambda t: (t.start_time, t.end_time, int(t.timeslot_id)))
            chains: list[int] = []
            current = 1
            for i in range(len(ordered) - 1):
                if ordered[i].end_time == ordered[i + 1].start_time:
                    current += 1
                else:
                    chains.append(current)
                    current = 1
            chains.append(current)
            return chains

        def _max_no_three_consecutive(n: int) -> int:
            return int(n - (n // 3)) if n > 0 else 0

        def _max_no_two_consecutive(n: int) -> int:
            return int((n + 1) // 2) if n > 0 else 0

        by_day: dict[str, list[models.Timeslot]] = {}
        for ts in timeslots:
            by_day.setdefault(str(ts.day_of_week), []).append(ts)

        hc7_capacity_week = 0
        hc9_lab_capacity_week = 0
        chains_debug: list[str] = []
        for day, day_ts in sorted(by_day.items(), key=lambda kv: kv[0]):
            chains = _day_chains(day_ts)
            if not chains:
                continue
            hc7_day = sum(_max_no_three_consecutive(n) for n in chains)
            hc9_day = sum(_max_no_two_consecutive(n) for n in chains)
            hc7_capacity_week += hc7_day
            hc9_lab_capacity_week += hc9_day
            chains_debug.append(f"- {day}: timeslots={len(day_ts)}, chains={chains}, HC7max={hc7_day}, HC9labmax={hc9_day}")

        prof_meeting_counts: dict[int, int] = {}
        prof_lab_counts: dict[int, int] = {}
        prof_lecture_counts: dict[int, int] = {}
        section_meeting_counts: dict[str, int] = {}
        section_lab_counts: dict[str, int] = {}
        section_lecture_counts: dict[str, int] = {}
        for off_id, mtype in meeting_keys:
            off = offering_by_id.get(off_id)
            if not off:
                continue
            prof_id = getattr(off, "professor_id", None)
            section_id = (str(getattr(off, "section_id", "")) or "").strip()
            if prof_id is not None:
                pid = int(prof_id)
                prof_meeting_counts[pid] = prof_meeting_counts.get(pid, 0) + 1
                if str(mtype) == "lab":
                    prof_lab_counts[pid] = prof_lab_counts.get(pid, 0) + 1
                elif str(mtype) == "lecture":
                    prof_lecture_counts[pid] = prof_lecture_counts.get(pid, 0) + 1
            if section_id:
                section_meeting_counts[section_id] = section_meeting_counts.get(section_id, 0) + 1
                if str(mtype) == "lab":
                    section_lab_counts[section_id] = section_lab_counts.get(section_id, 0) + 1
                elif str(mtype) == "lecture":
                    section_lecture_counts[section_id] = section_lecture_counts.get(section_id, 0) + 1

        # If labs are intended to occupy two adjacent timeslots (3h block in 1.5h grid),
        # a necessary condition is: lecture_count + 2*lab_count <= HC7/HC8 capacity.
        prof_required_slots_if_lab_double: dict[int, int] = {
            pid: int(prof_lecture_counts.get(pid, 0) + 2 * prof_lab_counts.get(pid, 0)) for pid in prof_meeting_counts.keys()
        }
        section_required_slots_if_lab_double: dict[str, int] = {
            sid: int(section_lecture_counts.get(sid, 0) + 2 * section_lab_counts.get(sid, 0)) for sid in section_meeting_counts.keys()
        }

        def _top_over_capacity(items: list[tuple[str, int, int]], header: str, limit: int = 10) -> list[str]:
            over = [it for it in items if it[1] > it[2]]
            if not over:
                return []
            over.sort(key=lambda x: (x[1] - x[2]), reverse=True)
            out = [header]
            for label, cnt, cap in over[:limit]:
                out.append(f"- {label}: meetings={cnt} > capacity={cap}")
            return out

        capacity_lines = [
            "Consecutive-constraint capacity diagnostics (necessary conditions):",
            f"- HC7/HC8 theoretical weekly capacity (no 3 consecutive)={hc7_capacity_week}",
            f"- HC9 theoretical weekly lab capacity (no consecutive labs)={hc9_lab_capacity_week}",
        ]
        if chains_debug:
            capacity_lines.append("Timeslot chains by day:")
            capacity_lines += chains_debug

        capacity_lines += _top_over_capacity(
            [(f"professor_id={pid}", cnt, hc7_capacity_week) for pid, cnt in prof_meeting_counts.items()],
            "Necessary infeasibility: professor meetings exceed HC7/HC8 capacity",
        )
        capacity_lines += _top_over_capacity(
            [(f"section_id={sid}", cnt, hc7_capacity_week) for sid, cnt in section_meeting_counts.items()],
            "Necessary infeasibility: section meetings exceed HC7/HC8 capacity",
        )
        capacity_lines += _top_over_capacity(
            [(f"professor_id={pid}", cnt, hc7_capacity_week) for pid, cnt in prof_required_slots_if_lab_double.items()],
            "Necessary infeasibility (if labs are double-slot): professor minimum required occupied slots (lecture=1, lab=2) exceed HC7/HC8 capacity",
        )
        capacity_lines += _top_over_capacity(
            [(f"section_id={sid}", cnt, hc7_capacity_week) for sid, cnt in section_required_slots_if_lab_double.items()],
            "Necessary infeasibility (if labs are double-slot): section minimum required occupied slots (lecture=1, lab=2) exceed HC7/HC8 capacity",
        )
        capacity_lines += _top_over_capacity(
            [(f"professor_id={pid}", cnt, hc9_lab_capacity_week) for pid, cnt in prof_lab_counts.items()],
            "Necessary infeasibility: professor lab meetings exceed HC9 capacity",
        )
        capacity_lines += _top_over_capacity(
            [(f"section_id={sid}", cnt, hc9_lab_capacity_week) for sid, cnt in section_lab_counts.items()],
            "Necessary infeasibility: section lab meetings exceed HC9 capacity",
        )

        details += "\n" + "\n".join(capacity_lines)

        # Prefer clingo's own result string when available.
        if clingo_result:
            # Include minimal JSON + stderr/stdout previews to help diagnose UNKNOWN/UNSAT cases.
            extra = ""
            try:
                models_info = data.get("Models") if isinstance(data, dict) else None
                solve_info = data.get("Solve") if isinstance(data, dict) else None
                if models_info is not None:
                    extra += f"\nclingo Models: {models_info}"
                if solve_info is not None:
                    extra += f"\nclingo Solve: {solve_info}"
            except Exception:
                pass

            if stderr_preview:
                extra += f"\nclingo stderr preview: {stderr_preview[:500]}" if len(stderr_preview) > 500 else f"\nclingo stderr preview: {stderr_preview}"
            if stdout_preview:
                sp = stdout_preview[:500] + "..." if len(stdout_preview) > 500 else stdout_preview
                extra += f"\nclingo stdout preview: {sp}"

            solver_run.error_message = f"ASP solver returned {clingo_result} for the given inputs." + extra + details
        else:
            # If clingo emitted JSON but no Result, include minimal debug info.
            # (We also include stderr/stdout previews to aid diagnosing cases where clingo emits warnings
            # or non-JSON output despite a zero return code.)
            if len(stdout_preview) > 500:
                stdout_preview = stdout_preview[:500] + "..."
            stderr_preview_local = stderr_preview
            if len(stderr_preview_local) > 500:
                stderr_preview_local = stderr_preview_local[:500] + "..."
            try:
                keys = sorted([str(k) for k in data.keys()]) if isinstance(data, dict) else []
            except Exception:
                keys = []

            extra = ""
            if keys:
                extra += f"\nclingo JSON keys: {', '.join(keys)}"
            if stdout_preview:
                extra += f"\nclingo stdout preview: {stdout_preview}"
            if stderr_preview_local:
                extra += f"\nclingo stderr preview: {stderr_preview_local}"

            solver_run.error_message = "ASP solver produced no satisfiable schedule for the given inputs." + extra + details
        db.commit()
        db.refresh(solver_run)
        return solver_run

    validator = ScheduleValidator(db)
    total_violations = 0
    total_penalty = 0

    timeslot_by_id = {ts.timeslot_id: ts for ts in timeslots}
    room_by_id = {r.room_id: r for r in rooms}

    created: list[models.GeneratedSchedule] = []

    day_order = {
        "Monday": 1,
        "Tuesday": 2,
        "Wednesday": 3,
        "Thursday": 4,
        "Friday": 5,
        "Saturday": 6,
        "Sunday": 7,
    }
    pair_pattern_by_days = {
        frozenset(["Monday", "Wednesday"]): "MW",
        frozenset(["Tuesday", "Thursday"]): "TTh",
        frozenset(["Friday", "Saturday"]): "FriSat",
    }

    # Determine lab slot requirements by offering (must match fact generation above).
    base_slot_hours = float(getattr(timeslots[0], "duration_hours", 0) or 1.5) if timeslots else 1.5
    lab_slots_by_offering_id: dict[int, int] = {}
    for off in offerings:
        try:
            lh = float(getattr(off.course, "lab_hours", 0) or 0) if off and off.course else 0.0
        except Exception:
            lh = 0.0
        if lh <= 0:
            continue
        lab_slots_by_offering_id[int(off.offering_id)] = 2 if lh >= (2.0 * float(base_slot_hours) - 1e-6) else 1

    grouped: dict[tuple[int, str, int, dt_time, dt_time], list[tuple[int, models.Timeslot]]] = {}
    grouped_lab2: dict[tuple[int, int, str], list[tuple[int, models.Timeslot]]] = {}
    for off_id, mtype, ts_id, room_id in model_atoms:
        ts = timeslot_by_id.get(ts_id)
        room = room_by_id.get(room_id)
        if not ts or not room:
            continue
        if str(mtype) == "lab" and int(lab_slots_by_offering_id.get(int(off_id), 1)) == 2:
            key2 = (int(off_id), int(room_id), str(ts.day_of_week))
            grouped_lab2.setdefault(key2, []).append((int(ts_id), ts))
        else:
            key = (int(off_id), str(mtype), int(room_id), ts.start_time, ts.end_time)
            grouped.setdefault(key, []).append((int(ts_id), ts))

    # Regular entries (including lectures and 1-slot labs)
    for (off_id, mtype, room_id, st, et), entries in grouped.items():
        entries_sorted = sorted(entries, key=lambda it: day_order.get(str(it[1].day_of_week), 999))
        days = [str(ts.day_of_week) for _, ts in entries_sorted]
        pattern = None
        if str(mtype) == "lecture" and len(entries_sorted) == 2:
            pattern = pair_pattern_by_days.get(frozenset(days))

        for idx, (ts_id, ts) in enumerate(entries_sorted, start=1):
            sched = models.GeneratedSchedule(
                offering_id=off_id,
                room_id=room_id,
                day_of_week=ts.day_of_week,
                start_time=st,
                end_time=et,
                timeslot_id=ts_id,
                meeting_type=mtype,
                meeting_pattern=pattern,
                meeting_instance=(idx if (pattern and len(entries_sorted) > 1) else 1),
                schedule_source="automated",
                solver_run_id=solver_run.solver_run_id,
            )
            db.add(sched)
            created.append(sched)

    # 2-slot labs: merge into a single 3-hour block on the same day
    for (off_id, room_id, day), entries in grouped_lab2.items():
        entries_sorted = sorted(entries, key=lambda it: (it[1].start_time, it[1].end_time, it[0]))
        if len(entries_sorted) < 2:
            # Fallback: store as-is
            for ts_id, ts in entries_sorted:
                sched = models.GeneratedSchedule(
                    offering_id=off_id,
                    room_id=room_id,
                    day_of_week=ts.day_of_week,
                    start_time=ts.start_time,
                    end_time=ts.end_time,
                    timeslot_id=ts_id,
                    meeting_type="lab",
                    meeting_pattern=None,
                    meeting_instance=1,
                    schedule_source="automated",
                    solver_run_id=solver_run.solver_run_id,
                )
                db.add(sched)
                created.append(sched)
            continue

        ts1_id, ts1 = entries_sorted[0]
        ts2_id, ts2 = entries_sorted[-1]
        sched = models.GeneratedSchedule(
            offering_id=off_id,
            room_id=room_id,
            day_of_week=ts1.day_of_week,
            start_time=ts1.start_time,
            end_time=ts2.end_time,
            timeslot_id=int(ts1_id),
            meeting_type="lab",
            meeting_pattern=None,
            meeting_instance=1,
            schedule_source="automated",
            solver_run_id=solver_run.solver_run_id,
        )
        db.add(sched)
        created.append(sched)

    db.commit()
    for sched in created:
        db.refresh(sched)

        val = validator.validate_schedule_entry(
            sched.offering_id,
            sched.room_id,
            sched.day_of_week,
            sched.start_time,
            sched.end_time,
            sched.timeslot_id,
            sched.meeting_type,
            solver_run_id=solver_run.solver_run_id,
            exclude_schedule_id=sched.schedule_id,
        )

        for v in val.get("violations", []):
            rule_code = v.get("rule_code") if isinstance(v, dict) else None
            message = v.get("message") if isinstance(v, dict) else str(v)
            if not rule_code:
                continue
            rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rule_code).first()
            if not rule:
                continue
            db.add(models.ScheduleViolation(schedule_id=sched.schedule_id, rule_id=rule.rule_id, violation_details=message))
            total_violations += 1
            total_penalty += int(rule.penalty_points or 0)

        for w in val.get("warnings", []):
            rule_code = w.get("rule_code") if isinstance(w, dict) else None
            message = w.get("message") if isinstance(w, dict) else str(w)
            if not rule_code:
                continue
            rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rule_code).first()
            if not rule:
                continue
            db.add(models.ScheduleViolation(schedule_id=sched.schedule_id, rule_id=rule.rule_id, violation_details=message))
            total_violations += 1
            total_penalty += int(rule.penalty_points or 0)

        db.commit()

    # Run-level constraints (HC7/HC8/HC9/SC2)
    run_level = validator.validate_run_constraints(solver_run.solver_run_id)
    for rec in run_level:
        schedule_id = int(rec.get("schedule_id"))
        rule_code = str(rec.get("rule_code"))
        message = str(rec.get("message"))
        rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rule_code).first()
        if not rule:
            continue
        db.add(models.ScheduleViolation(schedule_id=schedule_id, rule_id=rule.rule_id, violation_details=message))
        total_violations += 1
        total_penalty += int(rule.penalty_points or 0)

    db.commit()

    # If any HARD violations exist, treat the run as invalid and do not keep the produced schedules.
    hard_count = (
        db.query(models.ScheduleViolation)
        .join(models.ViolationRule, models.ScheduleViolation.rule_id == models.ViolationRule.rule_id)
        .join(models.GeneratedSchedule, models.ScheduleViolation.schedule_id == models.GeneratedSchedule.schedule_id)
        .filter(
            models.GeneratedSchedule.solver_run_id == solver_run.solver_run_id,
            models.ViolationRule.constraint_type == "hard",
        )
        .count()
    )

    duration = _time.time() - start
    solver_run.solver_time_seconds = round(duration, 2)
    solver_run.total_violations = total_violations
    solver_run.total_penalty_points = total_penalty

    if hard_count > 0:
        hard_summary = _summarize_hard_violations_for_run(db, solver_run.solver_run_id)
        # Remove invalid schedules (cascades to schedule_violations)
        db.query(models.GeneratedSchedule).filter(models.GeneratedSchedule.solver_run_id == solver_run.solver_run_id).delete(synchronize_session=False)
        solver_run.status = "failed"
        solver_run.error_message = (
            f"Invalid schedule: {hard_count} hard constraint violation(s) detected. Schedules were discarded."
            + ("\n" + hard_summary if hard_summary else "")
        )
        solver_run.total_violations = total_violations
        solver_run.total_penalty_points = total_penalty
        db.commit()
        db.refresh(solver_run)
        return solver_run

    solver_run.status = "completed"
    db.commit()
    db.refresh(solver_run)
    return solver_run

# ============================================================================
# SOLVER INTEGRATION
# ============================================================================

@router.post("/runs", response_model=schemas.SolverRunResponse, status_code=status.HTTP_201_CREATED)
def trigger_solver_run(
    academic_year: int, 
    semester: int, 
    solver_type: str = "lp",
    time_limit_seconds: int = Query(1200, ge=5, le=7200),
    background_tasks: BackgroundTasks = None,
    db: Session = Depends(get_db)
):
    """
    Trigger automatic scheduling solver run for a given academic year/semester.
    
    Parameters:
    - academic_year: Academic year (e.g., 2024)
    - semester: Semester (1 or 2)
    - solver_type: Type of solver to use ('asp' for Answer Set Programming or 'lp' for Linear Programming)
    
    This endpoint:
    1. Reads all required data from the database
    2. Exports to solver input format (ASP/ILP)
    3. Runs the solver
    4. Parses results
    5. Stores in generated_schedules and schedule_violations
    6. Records metadata in solver_runs
    """
    
    # Validate solver_type
    if solver_type not in ['asp', 'lp']:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="solver_type must be either 'asp' or 'lp'"
        )
    
    # Check if already running
    existing_run = db.query(models.SolverRun).filter(
        models.SolverRun.academic_year == academic_year,
        models.SolverRun.semester == semester,
        models.SolverRun.status == 'running'
    ).first()
    
    if existing_run:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Solver already running for {academic_year}-{semester}"
        )
    
    # Create solver run record
    solver_run = models.SolverRun(
        academic_year=academic_year,
        semester=semester,
        solver_type=solver_type,
        status="pending"
    )
    db.add(solver_run)
    db.commit()
    db.refresh(solver_run)
    
    # Update status to running and dispatch in background so the request returns immediately.
    solver_run.status = "running"
    db.commit()

    def _run_in_background(run_id: int, year: int, sem: int, stype: str) -> None:
        bg_db = SessionLocal()
        try:
            run = bg_db.query(models.SolverRun).filter(models.SolverRun.solver_run_id == run_id).first()
            if not run:
                return

            # If already cancelled/failed/deleted, do nothing.
            if run.status != "running":
                return

            # Reuse existing DB-driven solvers.
            if stype == "lp":
                _run_lp_solver_from_db(
                    bg_db,
                    academic_year=year,
                    semester=sem,
                    solver_run=run,
                    time_limit_seconds=int(time_limit_seconds),
                )
            else:
                _run_asp_solver_from_db(
                    bg_db,
                    academic_year=year,
                    semester=sem,
                    solver_run=run,
                    time_limit_seconds=int(time_limit_seconds),
                )
        except Exception as e:
            try:
                run = bg_db.query(models.SolverRun).filter(models.SolverRun.solver_run_id == run_id).first()
                if run and run.status == "running":
                    run.status = "failed"
                    run.error_message = f"Solver execution crashed: {e}"
                    bg_db.commit()
            except Exception:
                pass
        finally:
            try:
                bg_db.close()
            except Exception:
                pass

    # Use BackgroundTasks if provided (FastAPI will always provide it), fallback to sync if not.
    if background_tasks is not None:
        background_tasks.add_task(
            _run_in_background,
            solver_run.solver_run_id,
            academic_year,
            semester,
            solver_type,
        )
        db.refresh(solver_run)
        return solver_run

    # Fallback: synchronous execution (should rarely happen)
    try:
        offerings = _query_offerings_for_term(db, academic_year=academic_year, semester=semester)

        if not offerings:
            available_years = [y for (y,) in db.query(models.CourseOffering.academic_year).distinct().order_by(models.CourseOffering.academic_year).all()]
            available_terms = [
                {"academic_year": int(y), "semester": int(s)}
                for (y, s) in db.query(models.CourseOffering.academic_year, models.CourseOffering.semester)
                .distinct()
                .order_by(models.CourseOffering.academic_year, models.CourseOffering.semester)
                .all()
            ]
            available_semesters_for_year = [
                int(s)
                for (s,) in db.query(models.CourseOffering.semester)
                .filter(models.CourseOffering.academic_year == academic_year)
                .distinct()
                .order_by(models.CourseOffering.semester)
                .all()
            ]

            parts: list[str] = []
            if available_years:
                parts.append(f"Available academic_year values in course_offerings: {available_years}")
            if available_semesters_for_year:
                parts.append(
                    f"Available semester values for academic_year={academic_year}: {available_semesters_for_year}"
                )
            if available_terms:
                parts.append(f"Available (academic_year, semester) pairs: {available_terms}")

            hint = (" " + " | ".join(parts)) if parts else ""
            solver_run.status = "failed"
            solver_run.error_message = "No course offerings found for this academic year/semester." + hint
            db.commit()

            # Treat this as a normal (expected) failure and still return the run record.
            db.refresh(solver_run)
            return solver_run

        mastery_errors = _validate_offerings_mastery(db, offerings)
        if mastery_errors:
            solver_run.status = "failed"
            preview = "; ".join(mastery_errors[:5])
            extra = f" (+{len(mastery_errors) - 5} more)" if len(mastery_errors) > 5 else ""
            solver_run.error_message = "Offerings violate professor mastery/curriculum mapping: " + preview + extra
            db.commit()
            db.refresh(solver_run)
            return solver_run

        # Auto-repair: fill missing expected students and split oversize offerings into sections.
        # This replaces the previous behavior of failing HC11 for oversized single-section offerings.
        created_sections = _auto_fix_expected_and_split_oversize_offerings(db, offerings=offerings)
        if created_sections:
            # Reload after DB mutations so downstream logic sees the new offerings.
            offerings = _query_offerings_for_term(db, academic_year=academic_year, semester=semester)

        oversize_errors = _validate_oversize_requires_multiple_sections(db, offerings)
        if oversize_errors:
            solver_run.status = "failed"
            preview = "; ".join(oversize_errors[:5])
            extra = f" (+{len(oversize_errors) - 5} more)" if len(oversize_errors) > 5 else ""
            solver_run.error_message = "HC11 violated (oversize courses require multiple sections): " + preview + extra
            db.commit()
            db.refresh(solver_run)
            return solver_run
        
        # Preflight dependency checks so we fail fast with a clear message.
        if solver_type == "lp":
            try:
                import pulp  # noqa: F401
            except Exception:
                solver_run.status = "failed"
                solver_run.error_message = "Missing dependency 'pulp'. Install it in the backend environment (pip install pulp) to run the LP solver."
                db.commit()
                db.refresh(solver_run)
                return solver_run
            # Use a DB-driven LP solver so produced schedules map to real DB IDs/codes.
            return _run_lp_solver_from_db(
                db,
                academic_year=academic_year,
                semester=semester,
                solver_run=solver_run,
                time_limit_seconds=int(time_limit_seconds),
            )
        elif solver_type == "asp":
            # Use a DB-driven ASP solver so produced schedules map to real DB IDs.
            return _run_asp_solver_from_db(
                db,
                academic_year=academic_year,
                semester=semester,
                solver_run=solver_run,
                time_limit_seconds=int(time_limit_seconds),
            )

        # Attempt to invoke the existing solver runner scripts
        # The project includes `codes/asp/main.py` and `codes/lp/main.py` as runners.
        repo_root = Path(__file__).resolve().parents[3]
        runner_script = repo_root / "codes" / solver_type / "main.py"

        if not runner_script.exists():
            solver_run.status = "failed"
            solver_run.error_message = f"Runner script not found: {runner_script}"
            db.commit()
            db.refresh(solver_run)

            return solver_run

        # Execute the runner (it is responsible for reading templates / LP files in its folder)
        import time as _time
        start = _time.time()
        try:
            # Use a deterministic working directory and interpreter.
            # - cwd keeps any relative file accesses stable.
            # - sys.executable ensures we use the same venv as the API server.
            env = os.environ.copy()
            env.setdefault("PYTHONUTF8", "1")
            res = subprocess.run(
                [sys.executable, str(runner_script)],
                cwd=str(runner_script.parent),
                env=env,
                capture_output=True,
                text=True,
                check=False,
                timeout=300,
            )
            duration = _time.time() - start

            solver_run.solver_time_seconds = round(duration, 2)
            solver_run.total_violations = 0
            solver_run.total_penalty_points = 0

            if res.returncode == 0:
                # Try to parse solver outputs and persist schedules/violations
                try:
                    total_violations = 0
                    total_penalty = 0
                    validator = ScheduleValidator(db)
                    unmatched = []

                    if solver_type == 'asp':
                        out_json = repo_root / 'codes' / 'asp' / 'output' / 'schedule_output.json'
                        if out_json.exists():
                            with open(out_json, 'r', encoding='utf-8') as f:
                                data = json.load(f)

                            schedule_items = data.get('schedule', [])

                            for item in schedule_items:
                                # item: course_id or course_name etc.
                                day = item.get('day')
                                time_str = item.get('time') or ''
                                # attempt to parse start_time and end_time
                                start_time, end_time = parse_time_range(time_str)

                                # Map to DB entities - try multiple matching strategies
                                course = None
                                offering = None
                                code_val = get_course_code_from_item(item)
                                if code_val:
                                    # Try matching by course_code first
                                    course = db.query(models.Course).filter(models.Course.course_code == code_val).first()
                                    # If not found, try matching by course_name
                                    if not course:
                                        course = db.query(models.Course).filter(models.Course.course_name == code_val).first()
                                    # Also try with course_name field from item directly
                                    if not course and item.get('course_name'):
                                        course = db.query(models.Course).filter(models.Course.course_name == item.get('course_name')).first()
                                if course:
                                    offering = db.query(models.CourseOffering).filter(
                                        models.CourseOffering.course_id == course.course_id,
                                        models.CourseOffering.academic_year == academic_year,
                                        models.CourseOffering.semester == semester
                                    ).first()

                                # Room mapping - try multiple matching strategies
                                room = None
                                room_code_val = get_room_code_from_item(item)
                                if room_code_val:
                                    # Try matching by room_code first
                                    room = db.query(models.Room).filter(models.Room.room_code == room_code_val).first()
                                    # If not found, try matching by room_name
                                    if not room:
                                        room = db.query(models.Room).filter(models.Room.room_name == room_code_val).first()
                                    # Also try with room_name field from item directly
                                    if not room and item.get('room_name'):
                                        room = db.query(models.Room).filter(models.Room.room_code == item.get('room_name')).first()
                                        if not room:
                                            room = db.query(models.Room).filter(models.Room.room_name == item.get('room_name')).first()

                                # Timeslot lookup
                                timeslot = None
                                if day and start_time and end_time:
                                    try:
                                        st = dt_time.fromisoformat(start_time)
                                        et = dt_time.fromisoformat(end_time)
                                        timeslot = db.query(models.Timeslot).filter(
                                            models.Timeslot.day_of_week == day,
                                            models.Timeslot.start_time == st,
                                            models.Timeslot.end_time == et
                                        ).first()
                                    except Exception:
                                        timeslot = None

                                if offering and room:
                                    schedule = models.GeneratedSchedule(
                                        offering_id=offering.offering_id,
                                        room_id=room.room_id,
                                        day_of_week=day or 'Monday',
                                        start_time=timeslot.start_time if timeslot else None,
                                        end_time=timeslot.end_time if timeslot else None,
                                        timeslot_id=timeslot.timeslot_id if timeslot else None,
                                        meeting_type=item.get('meeting_type') or 'lecture',
                                        schedule_source='automated',
                                        solver_run_id=solver_run.solver_run_id
                                    )
                                    db.add(schedule)
                                    db.commit()
                                    db.refresh(schedule)

                                    # Validate and record violations
                                    val = validator.validate_schedule_entry(
                                        offering.offering_id,
                                        room.room_id,
                                        schedule.day_of_week,
                                        schedule.start_time,
                                        schedule.end_time,
                                        schedule.timeslot_id,
                                        schedule.meeting_type,
                                        solver_run_id=solver_run.solver_run_id,
                                        exclude_schedule_id=schedule.schedule_id,
                                    )
                                    # record violations
                                    for v in val.get('violations', []):
                                        rule_code = v.get('rule_code') if isinstance(v, dict) else None
                                        message = v.get('message') if isinstance(v, dict) else str(v)
                                        rule = None
                                        if rule_code:
                                            rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rule_code).first()
                                        if not rule:
                                            rule = db.query(models.ViolationRule).filter(models.ViolationRule.constraint_type == 'hard').first()
                                        if rule:
                                            sv = models.ScheduleViolation(schedule_id=schedule.schedule_id, rule_id=rule.rule_id, violation_details=message)
                                            db.add(sv)
                                            total_violations += 1
                                            total_penalty += rule.penalty_points

                                    for w in val.get('warnings', []):
                                        rule_code = w.get('rule_code') if isinstance(w, dict) else None
                                        message = w.get('message') if isinstance(w, dict) else str(w)
                                        rule = None
                                        if rule_code:
                                            rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rule_code).first()
                                        if not rule:
                                            rule = db.query(models.ViolationRule).filter(models.ViolationRule.constraint_type == 'soft').first()
                                        if rule:
                                            sv = models.ScheduleViolation(schedule_id=schedule.schedule_id, rule_id=rule.rule_id, violation_details=message)
                                            db.add(sv)
                                            total_violations += 1
                                            total_penalty += rule.penalty_points
                                    db.commit()
                                else:
                                    # persist unmatched ASP entry
                                    try:
                                        ue = models.UnmatchedSolverEntry(
                                            solver_run_id=solver_run.solver_run_id,
                                            raw_entry=json.dumps(item),
                                            mapped_course_code=course.course_code if course else None,
                                            mapped_room_code=room.room_code if room else None,
                                            offering_found=bool(offering),
                                            room_found=bool(room)
                                        )
                                        db.add(ue)
                                        db.commit()
                                    except Exception:
                                        try:
                                            db.rollback()
                                        except Exception:
                                            pass
                                        unmatched.append({
                                            "item": item,
                                            "course_matched": course.course_code if course else None,
                                            "room_matched": room.room_code if room else None,
                                            "offering_found": bool(offering),
                                            "room_found": bool(room)
                                        })

                    elif solver_type == 'lp':
                        out_csv = repo_root / 'codes' / 'lp' / 'output' / 'schedule_detailed.csv'
                        if out_csv.exists():
                            import csv as _csv

                            with open(out_csv, 'r', encoding='utf-8') as f:
                                reader = _csv.DictReader(f)
                                for row in reader:
                                    # row contains course_id, course_name, professor_id, room_id, day, start_time, end_time
                                    day = row.get('day')
                                    start_time = row.get('start_time')
                                    end_time = row.get('end_time')

                                    # Map using codes only via helper
                                    course = None
                                    offering = None
                                    code_val = get_course_code_from_item(row)
                                    if code_val:
                                        course = db.query(models.Course).filter(models.Course.course_code == code_val).first()
                                    if course:
                                        offering = db.query(models.CourseOffering).filter(
                                            models.CourseOffering.course_id == course.course_id,
                                            models.CourseOffering.academic_year == academic_year,
                                            models.CourseOffering.semester == semester
                                        ).first()

                                    # Room mapping
                                    room = None
                                    room_code_val = get_room_code_from_item(row)
                                    if room_code_val:
                                        room = db.query(models.Room).filter(models.Room.room_code == room_code_val).first()

                                    timeslot = None
                                    if day and start_time and end_time:
                                        try:
                                            st = dt_time.fromisoformat(start_time)
                                            et = dt_time.fromisoformat(end_time)
                                            timeslot = db.query(models.Timeslot).filter(
                                                models.Timeslot.day_of_week == day,
                                                models.Timeslot.start_time == st,
                                                models.Timeslot.end_time == et
                                            ).first()
                                        except Exception:
                                            timeslot = None

                                    if offering and room:
                                        schedule = models.GeneratedSchedule(
                                            offering_id=offering.offering_id,
                                            room_id=room.room_id,
                                            day_of_week=day or 'Monday',
                                            start_time=timeslot.start_time if timeslot else None,
                                            end_time=timeslot.end_time if timeslot else None,
                                            timeslot_id=timeslot.timeslot_id if timeslot else None,
                                            meeting_type='lecture',
                                            schedule_source='automated',
                                            solver_run_id=solver_run.solver_run_id
                                        )
                                        db.add(schedule)
                                        db.commit()
                                        db.refresh(schedule)

                                        # Validate and record violations
                                        val = validator.validate_schedule_entry(
                                            offering.offering_id,
                                            room.room_id,
                                            schedule.day_of_week,
                                            schedule.start_time,
                                            schedule.end_time,
                                            schedule.timeslot_id,
                                            schedule.meeting_type,
                                            solver_run_id=solver_run.solver_run_id,
                                            exclude_schedule_id=schedule.schedule_id,
                                        )
                                        for v in val.get('violations', []):
                                            rule_code = v.get('rule_code') if isinstance(v, dict) else None
                                            message = v.get('message') if isinstance(v, dict) else str(v)
                                            rule = None
                                            if rule_code:
                                                rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rule_code).first()
                                            if not rule:
                                                rule = db.query(models.ViolationRule).filter(models.ViolationRule.constraint_type == 'hard').first()
                                            if rule:
                                                sv = models.ScheduleViolation(schedule_id=schedule.schedule_id, rule_id=rule.rule_id, violation_details=message)
                                                db.add(sv)
                                                total_violations += 1
                                                total_penalty += rule.penalty_points
                                        for w in val.get('warnings', []):
                                            rule_code = w.get('rule_code') if isinstance(w, dict) else None
                                            message = w.get('message') if isinstance(w, dict) else str(w)
                                            rule = None
                                            if rule_code:
                                                rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rule_code).first()
                                            if not rule:
                                                rule = db.query(models.ViolationRule).filter(models.ViolationRule.constraint_type == 'soft').first()
                                            if rule:
                                                sv = models.ScheduleViolation(schedule_id=schedule.schedule_id, rule_id=rule.rule_id, violation_details=message)
                                                db.add(sv)
                                                total_violations += 1
                                                total_penalty += rule.penalty_points
                                        db.commit()
                                    else:
                                        # persist unmatched LP entry
                                        try:
                                            ue = models.UnmatchedSolverEntry(
                                                solver_run_id=solver_run.solver_run_id,
                                                raw_entry=json.dumps(row),
                                                mapped_course_code=course.course_code if course else None,
                                                mapped_room_code=room.room_code if room else None,
                                                offering_found=bool(offering),
                                                room_found=bool(room)
                                            )
                                            db.add(ue)
                                            db.commit()
                                        except Exception:
                                            try:
                                                db.rollback()
                                            except Exception:
                                                pass
                                            unmatched.append({
                                                "row": row,
                                                "course_matched": course.course_code if course else None,
                                                "room_matched": room.room_code if room else None,
                                                "offering_found": bool(offering),
                                                "room_found": bool(room)
                                            })

                    # If there are unmatched entries, write them to a log file for review
                    try:
                        if unmatched:
                            log_dir = repo_root / 'backend' / 'solver_logs'
                            log_dir.mkdir(parents=True, exist_ok=True)
                            ts = datetime.utcnow().strftime('%Y%m%dT%H%M%SZ')
                            out_path = log_dir / f'unmatched_solver_entries_{solver_run.solver_run_id}_{ts}.json'
                            with open(out_path, 'w', encoding='utf-8') as lf:
                                json.dump(unmatched, lf, indent=2, default=str)
                    except Exception:
                        # non-fatal; continue to update totals
                        pass

                    # Update solver run totals
                    solver_run.total_violations = total_violations
                    solver_run.total_penalty_points = total_penalty
                    db.commit()

                except Exception:
                    # If parsing/persisting fails, still mark run completed but record note
                    solver_run.status = "completed"
                    db.commit()
                    db.refresh(solver_run)
                    return solver_run

                solver_run.status = "completed"
                db.commit()
                db.refresh(solver_run)
                return solver_run
            else:
                solver_run.status = "failed"
                # store stderr for debugging
                solver_run.error_message = (res.stderr or res.stdout)[:2000]
                db.commit()
                db.refresh(solver_run)
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail=f"Solver execution failed: see solver_run.error_message for details"
                )
        except HTTPException as e:
            # Preserve HTTPException details (str(HTTPException) is often empty).
            solver_run.status = "failed"
            solver_run.error_message = str(getattr(e, "detail", "")) or "Solver failed"
            db.commit()
            db.refresh(solver_run)
            return solver_run
        except Exception as e:
            solver_run.status = "failed"
            solver_run.error_message = f"{type(e).__name__}: {e}" if str(e) else f"{type(e).__name__}"
            db.commit()
            db.refresh(solver_run)

            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Solver execution failed: {solver_run.error_message}"
            )
        
    except HTTPException as e:
        solver_run.status = "failed"
        solver_run.error_message = str(getattr(e, "detail", "")) or "Solver failed"
        db.commit()
        db.refresh(solver_run)
        return solver_run


@router.post("/runs/{solver_run_id}/cancel", response_model=schemas.SolverRunResponse)
def cancel_solver_run(solver_run_id: int, db: Session = Depends(get_db)):
    """Cancel a running solver run.

    Note: status enum does not include 'cancelled', so we mark it as 'failed' with a clear message.
    Background solver execution will periodically check status and stop early.
    """
    run = db.query(models.SolverRun).filter(models.SolverRun.solver_run_id == solver_run_id).first()
    if not run:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Solver run not found")

    if run.status in ("completed", "failed"):
        return run

    run.status = "failed"
    run.error_message = "Cancelled by user."
    db.commit()
    db.refresh(run)
    return run

@router.get("/runs", response_model=List[schemas.SolverRunResponse])
def list_solver_runs(
    academic_year: int = None,
    semester: int = None,
    status: str = None,
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db)
):
    """Get all solver runs with optional filters"""
    query = db.query(models.SolverRun)
    
    if academic_year:
        query = query.filter(models.SolverRun.academic_year == academic_year)
    
    if semester:
        query = query.filter(models.SolverRun.semester == semester)
    
    if status:
        query = query.filter(models.SolverRun.status == status)
    
    runs = query.order_by(models.SolverRun.run_timestamp.desc()).offset(skip).limit(limit).all()
    return runs

@router.get("/runs/{solver_run_id}", response_model=schemas.SolverRunResponse)
def get_solver_run(solver_run_id: int, db: Session = Depends(get_db)):
    """Get details of a specific solver run"""
    run = db.query(models.SolverRun).filter(
        models.SolverRun.solver_run_id == solver_run_id
    ).first()
    
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Solver run with id {solver_run_id} not found"
        )
    
    return run

@router.get("/runs/{solver_run_id}/schedules", response_model=List[schemas.GeneratedScheduleResponse])
def get_solver_run_schedules(solver_run_id: int, db: Session = Depends(get_db)):
    """Get all schedules generated by a solver run"""
    run = db.query(models.SolverRun).filter(
        models.SolverRun.solver_run_id == solver_run_id
    ).first()

    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Solver run with id {solver_run_id} not found"
        )

    schedules = db.query(models.GeneratedSchedule).filter(
        models.GeneratedSchedule.solver_run_id == solver_run_id
    ).all()

    # If the solver run exists but hasn't produced schedules yet, return an empty list.
    return schedules

@router.get("/runs/{solver_run_id}/statistics")
def get_solver_run_statistics(solver_run_id: int, db: Session = Depends(get_db)):
    """Get statistics for a solver run"""
    run = db.query(models.SolverRun).filter(
        models.SolverRun.solver_run_id == solver_run_id
    ).first()
    
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Solver run with id {solver_run_id} not found"
        )
    
    schedules = db.query(models.GeneratedSchedule).filter(
        models.GeneratedSchedule.solver_run_id == solver_run_id
    ).all()
    
    total_violations = 0
    hard_violations = 0
    soft_violations = 0
    schedules_with_no_violations = 0
    
    for schedule in schedules:
        violations = db.query(models.ScheduleViolation).filter(
            models.ScheduleViolation.schedule_id == schedule.schedule_id
        ).all()
        
        total_violations += len(violations)
        
        for violation in violations:
            rule = violation.rule
            if rule and rule.constraint_type == 'hard':
                hard_violations += 1
            else:
                soft_violations += 1
        if len(violations) == 0:
            schedules_with_no_violations += 1
    
    # CSR (Constraint Satisfaction Rate) based on point-metric system.
    # max_penalty_points is modeled as: schedule_count * sum(penalty_points for all rules)
    # CSR = (max_penalty - total_penalty) / max_penalty * 100
    rules = db.query(models.ViolationRule).all()
    thesis_rules = [r for r in rules if isinstance(r.rule_code, str) and (r.rule_code.startswith("HC") or r.rule_code.startswith("SC"))]
    sum_rule_penalties = sum(int(r.penalty_points or 0) for r in thesis_rules)
    max_penalty_points = len(schedules) * sum_rule_penalties
    if len(schedules) == 0:
        csr = 0.0
    elif max_penalty_points <= 0:
        csr = 100.0
    else:
        csr = max(0.0, min(100.0, (max_penalty_points - float(run.total_penalty_points or 0)) / max_penalty_points * 100.0))

    return {
        "solver_run_id": solver_run_id,
        "status": run.status,
        "academic_year": run.academic_year,
        "semester": run.semester,
        "schedule_count": len(schedules),
        "total_violations": total_violations,
        "hard_violations": hard_violations,
        "soft_violations": soft_violations,
        "total_penalty_points": run.total_penalty_points,
        "max_penalty_points": max_penalty_points,
        "solver_time_seconds": run.solver_time_seconds,
        "run_timestamp": run.run_timestamp,
        "compliance_percentage": csr,
    }

@router.delete("/runs/{solver_run_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_solver_run(solver_run_id: int, db: Session = Depends(get_db)):
    """Delete a solver run and its generated schedules.

    Important: In the schema, generated_schedules.solver_run_id uses ON DELETE SET NULL,
    so deleting the run alone would leave schedules behind (they would still appear in
    the View Schedules page). We explicitly delete the generated schedules for the run.
    """
    run = db.query(models.SolverRun).filter(
        models.SolverRun.solver_run_id == solver_run_id
    ).first()
    
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Solver run with id {solver_run_id} not found"
        )
    
    # Explicitly delete schedules for this run (and their violations), then delete the run.
    schedule_ids = [
        sid
        for (sid,) in db.query(models.GeneratedSchedule.schedule_id)
        .filter(models.GeneratedSchedule.solver_run_id == solver_run_id)
        .all()
    ]

    if schedule_ids:
        db.query(models.ScheduleViolation).filter(
            models.ScheduleViolation.schedule_id.in_(schedule_ids)
        ).delete(synchronize_session=False)

    db.query(models.GeneratedSchedule).filter(
        models.GeneratedSchedule.solver_run_id == solver_run_id
    ).delete(synchronize_session=False)

    # Also remove any unmatched entries tied to this run (defensive; should CASCADE).
    db.query(models.UnmatchedSolverEntry).filter(
        models.UnmatchedSolverEntry.solver_run_id == solver_run_id
    ).delete(synchronize_session=False)

    db.delete(run)
    db.commit()
    
    return None

# ============================================================================
# HELPER FUNCTIONS (To be implemented)
# ============================================================================

def generate_solver_input(db: Session, academic_year: int, semester: int) -> str:
    """
    Generate solver input format (ASP/ILP) from database.
    
    Should extract:
    - Courses, professors, rooms, timeslots
    - Professor availability constraints
    - Course timeslot requirements
    - Room constraints
    - Curriculum rules
    - Violation rules
    """
    # TODO: Implement solver input generation
    return ""

def execute_solver(input_data: str) -> dict:
    """
    Execute solver with generated input and parse results.
    
    Returns dict with:
    - status: success/failure
    - schedules: list of scheduled entries
    - violations: list of violations
    - runtime: solver execution time
    """
    # TODO: Implement solver execution
    return {
        "status": "success",
        "schedules": [],
        "violations": [],
        "runtime": 0
    }

def parse_solver_output(output: str) -> dict:
    """Parse solver output into structured format"""
    # TODO: Implement output parsing
    return {}

def store_solver_results(db: Session, solver_run_id: int, schedules: List[dict], 
                        violations: List[dict]):
    """Store solver results in database"""
    # TODO: Implement result storage
    pass
