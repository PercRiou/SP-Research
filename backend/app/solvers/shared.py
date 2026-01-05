"""Shared scheduling helpers.

This module exists to keep solver implementations (LP/ASP) out of the FastAPI router.
It must not import the router to avoid circular imports.
"""

from __future__ import annotations

import math
from datetime import date as dt_date, time as dt_time
from typing import Iterable

from sqlalchemy import desc, func
from sqlalchemy.orm import Session

from app import models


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
    ts_sorted = sorted(timeslots, key=lambda t: (str(t.day_of_week), t.start_time, t.end_time, t.timeslot_id))
    for i in range(len(ts_sorted)):
        for j in range(i + 1, len(ts_sorted)):
            t1 = ts_sorted[i]
            t2 = ts_sorted[j]
            if t1.day_of_week != t2.day_of_week:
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

    for _day, day_ts in by_day.items():
        for i in range(len(day_ts) - 1):
            t1 = day_ts[i]
            t2 = day_ts[i + 1]
            if t1.end_time == t2.start_time:
                pairs.append((t1.timeslot_id, t2.timeslot_id))
    return pairs


def _build_consecutive_triplets(timeslots: list[models.Timeslot]) -> list[tuple[int, int, int]]:
    """Return (t1, t2, t3) where t1->t2 and t2->t3 are adjacent on the same day."""

    triplets: list[tuple[int, int, int]] = []
    ts_sorted = sorted(timeslots, key=lambda t: (str(t.day_of_week), t.start_time, t.end_time, t.timeslot_id))
    by_day: dict[str, list[models.Timeslot]] = {}
    for t in ts_sorted:
        by_day.setdefault(str(t.day_of_week), []).append(t)

    for _day, day_ts in by_day.items():
        for i in range(len(day_ts) - 2):
            t1 = day_ts[i]
            t2 = day_ts[i + 1]
            t3 = day_ts[i + 2]
            if t1.end_time == t2.start_time and t2.end_time == t3.start_time:
                triplets.append((t1.timeslot_id, t2.timeslot_id, t3.timeslot_id))
    return triplets


def _term_start_date(academic_year: int, semester: int) -> dt_date:
    """Convert (academic_year start, semester) to an approximate term start date."""

    if semester == 2:
        return dt_date(academic_year + 1, 1, 1)
    return dt_date(academic_year, 9, 1)


def _query_offerings_for_term(db: Session, *, academic_year: int, semester: int) -> list[models.CourseOffering]:
    """Offerings for the requested academic year and semester."""

    return (
        db.query(models.CourseOffering)
        .filter(
            models.CourseOffering.academic_year == academic_year,
            models.CourseOffering.semester == semester,
        )
        .all()
    )


def _validate_offerings_mastery(db: Session, offerings: list[models.CourseOffering]) -> list[str]:
    """Validate professor assignment and department mapping per offering."""

    if not offerings:
        return []

    errors: list[str] = []
    for off in offerings:
        prof = off.professor
        course = off.course
        if not prof or not course:
            continue

        off_dept = getattr(off, "department_id", None)
        if off_dept is not None:
            if str(prof.department_id) == str(off_dept):
                continue

            course_depts = db.query(models.CourseDepartment).filter(models.CourseDepartment.course_id == off.course_id).all()
            course_dept_ids = {cd.department_id for cd in course_depts}
            if course_dept_ids and prof.department_id in course_dept_ids:
                continue

            if course_dept_ids:
                errors.append(
                    f"offering_id={off.offering_id}: professor_id={prof.professor_id} department_id={prof.department_id} "
                    f"not eligible for offering.department_id={off_dept} (course_departments={sorted(course_dept_ids)})"
                )
            else:
                errors.append(
                    f"offering_id={off.offering_id}: professor_id={prof.professor_id} department_id={prof.department_id} "
                    f"does not match offering.department_id={off_dept}"
                )
            continue

        # Fallback only when offering.department_id is missing.
        course_depts = db.query(models.CourseDepartment).filter(models.CourseDepartment.course_id == off.course_id).all()
        course_dept_ids = {cd.department_id for cd in course_depts}
        if course_dept_ids and prof.department_id not in course_dept_ids:
            errors.append(
                f"offering_id={off.offering_id}: professor_id={prof.professor_id} department_id={prof.department_id} "
                f"not in course_departments={sorted(course_dept_ids)}"
            )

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
    """Best-effort default when expected_student_count is missing."""

    if max_any_capacity <= 0:
        return 0

    has_lab = bool(course and int(getattr(course, "lab_hours", 0) or 0) > 0)
    limit = max_lab_capacity if has_lab else max_any_capacity
    if limit <= 0:
        return 0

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
    """Generate a short, unique section_id within 10 chars."""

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

    candidate = (base[:9] + "X") if len(base) >= 9 else (base + "X")
    if len(candidate) > 10:
        candidate = candidate[:10]
    return candidate


def _auto_fix_expected_and_split_oversize_offerings(
    db: Session,
    *,
    offerings: list[models.CourseOffering],
) -> int:
    """Ensure offerings have expected_student_count and split oversize offerings into sections."""

    if not offerings:
        return 0

    max_any_capacity, max_lab_capacity = _compute_capacity_limits(db)
    if max_any_capacity <= 0:
        return 0

    existing_by_term_course: dict[tuple[int, int, int], set[str]] = {}
    for off in offerings:
        key = (int(off.course_id), int(off.academic_year), int(off.semester))
        existing_by_term_course.setdefault(key, set()).add(str(off.section_id))

    created = 0
    for off in offerings:
        course = off.course
        has_lab = bool(course and int(getattr(course, "lab_hours", 0) or 0) > 0)
        capacity_limit = max_lab_capacity if has_lab else max_any_capacity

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

        sections_needed = int(math.ceil(expected / float(capacity_limit)))
        if sections_needed <= 1:
            continue

        base_size = expected // sections_needed
        remainder = expected % sections_needed
        sizes = [base_size + (1 if i < remainder else 0) for i in range(sections_needed)]

        term_course_key = (int(off.course_id), int(off.academic_year), int(off.semester))
        existing = existing_by_term_course.setdefault(term_course_key, set())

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
                department_id=off.department_id,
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
        db.commit()

    return created


def _validate_oversize_requires_multiple_sections(db: Session, offerings: list[models.CourseOffering]) -> list[str]:
    """HC11 preflight: oversize courses must have 2+ sections."""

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

            if lecture_hours > 0 and expected > max_any_capacity and section_count < 2:
                errors.append(
                    f"course_id={course_id} expected_student_count={expected} exceeds max_room_capacity={max_any_capacity} but has only {section_count} section(s)"
                )
                break

            if lab_hours > 0 and expected > max_lab_capacity and section_count < 2:
                errors.append(
                    f"course_id={course_id} lab expected_student_count={expected} exceeds max_lab_room_capacity={max_lab_capacity} but has only {section_count} section(s)"
                )
                break

    return errors
