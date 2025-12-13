"""
Scheduler (Solver Integration) API endpoints
"""
import sys
import os
import subprocess
import json
import tempfile
from pathlib import Path
from datetime import datetime, date as dt_date, time as dt_time
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app import models, schemas
from app.validators import ScheduleValidator
from app.utils.solver_mapping import get_course_code_from_item, get_room_code_from_item, parse_time_range

router = APIRouter()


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
    """Offerings for the requested AY/semester whose curriculum version is active."""
    term_start = _term_start_date(academic_year, semester)
    return (
        db.query(models.CourseOffering)
        .join(models.CurriculumVersion, models.CourseOffering.curriculum_version_id == models.CurriculumVersion.curriculum_version_id)
        .filter(
            models.CourseOffering.academic_year == academic_year,
            models.CourseOffering.semester == semester,
            models.CurriculumVersion.active_from <= term_start,
            (models.CurriculumVersion.active_until == None) | (models.CurriculumVersion.active_until >= term_start),  # noqa: E711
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


def _run_lp_solver_from_db(
    db: Session,
    *,
    academic_year: int,
    semester: int,
    solver_run: models.SolverRun,
) -> models.SolverRun:
    import time as _time
    import pulp as lp

    start = _time.time()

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
                    f"offering_id={off.offering_id} is_professor_locked=true but professor_id is NULL"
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
                    f"offering_id={off.offering_id} has no eligible professors (mastery mismatch)"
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

    for off in offerings:
        course = off.course
        if not course:
            continue

        expected_students = int(getattr(off, "expected_student_count", 0) or 0)
        prof_id = off.professor_id
        section_id = str(off.section_id)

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

    for mk in meeting_keys:
        off_id, meeting_type = mk
        off = next((o for o in offerings if o.offering_id == off_id), None)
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

        ts_rows = course_ts_map.get((off.course_id, meeting_type), [])
        if not ts_rows:
            allowed_ts_ids = {t.timeslot_id for t in timeslots}
        else:
            required_ids = {r.timeslot_id for r in ts_rows if r.is_required}
            allowed_ids = {r.timeslot_id for r in ts_rows}
            allowed_ts_ids = required_ids if required_ids else allowed_ids

        # Professor fixed availability: if fixed rows exist, only those are allowed
        fixed_allowed = fixed_map.get(prof_id)
        if fixed_allowed:
            allowed_ts_ids = allowed_ts_ids.intersection(fixed_allowed)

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
            solver_run.status = "failed"
            solver_run.error_message = f"No compatible rooms for offering_id={off_id} meeting_type={meeting_type} (students={expected_students})."
            db.commit()
            db.refresh(solver_run)
            return solver_run

        pairs: list[tuple[int, int]] = []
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

        if not pairs:
            solver_run.status = "failed"
            solver_run.error_message = f"No feasible (room, timeslot) options for offering_id={off_id} meeting_type={meeting_type} after constraints."
            db.commit()
            db.refresh(solver_run)
            return solver_run

        candidates[mk] = pairs

    # LP model: assign each meeting to exactly one (room, timeslot)
    model = lp.LpProblem("Scheduling_DB_LP", sense=lp.LpMinimize)
    x: dict[tuple[int, str, int, int], lp.LpVariable] = {}

    for (off_id, mtype), pairs in candidates.items():
        for room_id, timeslot_id in pairs:
            x[(off_id, mtype, room_id, timeslot_id)] = lp.LpVariable(f"x_{off_id}_{mtype}_{room_id}_{timeslot_id}", cat=lp.LpBinary)

    # Each meeting scheduled exactly once
    for mk in candidates.keys():
        off_id, mtype = mk
        vars_for_meeting = [v for (oid, mt, _, _), v in x.items() if oid == off_id and mt == mtype]
        model += lp.lpSum(vars_for_meeting) == 1

    # Room cannot host multiple offerings in overlapping timeslots
    for room in rooms:
        for ts in timeslots:
            vars_for_room_ts = [v for (oid, mt, rid, tid), v in x.items() if rid == room.room_id and tid == ts.timeslot_id]
            if vars_for_room_ts:
                model += lp.lpSum(vars_for_room_ts) <= 1
        for t1_id, t2_id in overlap_pairs:
            vars_for_room_overlap = [v for (oid, mt, rid, tid), v in x.items() if rid == room.room_id and tid in (t1_id, t2_id)]
            if vars_for_room_overlap:
                model += lp.lpSum(vars_for_room_overlap) <= 1

    # Professor cannot teach multiple offerings in overlapping timeslots
    prof_ids = set(meeting_professor.values())
    for prof_id in prof_ids:
        for ts in timeslots:
            vars_for_prof_ts = [v for (oid, mt, rid, tid), v in x.items() if meeting_professor.get((oid, mt)) == prof_id and tid == ts.timeslot_id]
            if vars_for_prof_ts:
                model += lp.lpSum(vars_for_prof_ts) <= 1
        for t1_id, t2_id in overlap_pairs:
            vars_for_prof_overlap = [v for (oid, mt, rid, tid), v in x.items() if meeting_professor.get((oid, mt)) == prof_id and tid in (t1_id, t2_id)]
            if vars_for_prof_overlap:
                model += lp.lpSum(vars_for_prof_overlap) <= 1

    # HC7: no three consecutive classes for a professor
    for prof_id in prof_ids:
        for t1_id, t2_id, t3_id in triplets:
            vars_for_prof_triplet = [
                v
                for (oid, mt, rid, tid), v in x.items()
                if meeting_professor.get((oid, mt)) == prof_id and tid in (t1_id, t2_id, t3_id)
            ]
            if vars_for_prof_triplet:
                model += lp.lpSum(vars_for_prof_triplet) <= 2

    # HC8: no three consecutive classes for a section
    sections = set(meeting_section.values())
    for section_id in sections:
        for t1_id, t2_id, t3_id in triplets:
            vars_for_section_triplet = [
                v
                for (oid, mt, rid, tid), v in x.items()
                if meeting_section.get((oid, mt)) == section_id and tid in (t1_id, t2_id, t3_id)
            ]
            if vars_for_section_triplet:
                model += lp.lpSum(vars_for_section_triplet) <= 2

    # HC9: no two consecutive lab meetings (professor + section)
    for prof_id in prof_ids:
        for t1_id, t2_id in adjacent_pairs:
            vars_for_lab_pair = [
                v
                for (oid, mt, rid, tid), v in x.items()
                if mt == "lab" and meeting_professor.get((oid, mt)) == prof_id and tid in (t1_id, t2_id)
            ]
            if vars_for_lab_pair:
                model += lp.lpSum(vars_for_lab_pair) <= 1

    for section_id in sections:
        for t1_id, t2_id in adjacent_pairs:
            vars_for_lab_pair = [
                v
                for (oid, mt, rid, tid), v in x.items()
                if mt == "lab" and meeting_section.get((oid, mt)) == section_id and tid in (t1_id, t2_id)
            ]
            if vars_for_lab_pair:
                model += lp.lpSum(vars_for_lab_pair) <= 1

    # Objective: minimize soft constraint penalties (SC1, SC3)
    soft_terms: list = []
    for key, var in x.items():
        soft_terms.append(int(penalty_nonpreferred.get(key, 0)) * var)
        soft_terms.append(int(penalty_custodian.get(key, 0)) * var)

    model += lp.lpSum(soft_terms) if soft_terms else 0

    try:
        solver = lp.PULP_CBC_CMD(msg=False, timeLimit=60)
        status = model.solve(solver)
    except Exception as e:
        solver_run.status = "failed"
        solver_run.error_message = f"LP solve failed to run: {e}"
        db.commit()
        db.refresh(solver_run)
        return solver_run

    if lp.LpStatus[status] not in ("Optimal", "Feasible"):
        solver_run.status = "failed"
        solver_run.error_message = f"No feasible schedule found (status={lp.LpStatus[status]})."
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
            db.query(models.GeneratedSchedule).filter(models.GeneratedSchedule.solver_run_id == solver_run.solver_run_id).delete(synchronize_session=False)
            solver_run.status = "failed"
            solver_run.error_message = f"Invalid schedule: {hard_count} hard constraint violation(s) detected. Schedules were discarded."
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
) -> models.SolverRun:
    import time as _time

    start = _time.time()

    try:
        import clingo  # type: ignore
    except Exception as e:
        solver_run.status = "failed"
        solver_run.error_message = f"Missing dependency 'clingo' in the backend environment: {e}"
        db.commit()
        db.refresh(solver_run)
        return solver_run

    offerings = _query_offerings_for_term(db, academic_year=academic_year, semester=semester)
    if not offerings:
        solver_run.status = "failed"
        solver_run.error_message = "No course offerings found for this academic year/semester"
        db.commit()
        db.refresh(solver_run)
        return solver_run

    rooms = db.query(models.Room).all()
    timeslots = db.query(models.Timeslot).filter(models.Timeslot.is_blocked == False).all()  # noqa: E712
    if not rooms or not timeslots:
        solver_run.status = "failed"
        solver_run.error_message = "Missing rooms or available timeslots to schedule."
        db.commit()
        db.refresh(solver_run)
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

    for off in offerings:
        if not off.course:
            continue

        students = int(getattr(off, "expected_student_count", 0) or 0)
        section_id = str(off.section_id)
        if section_id not in section_to_key:
            section_to_key[section_id] = next_section_key
            next_section_key += 1
        section_key = section_to_key[section_id]

        # Model lecture + lab meetings separately
        lecture_hours = int(getattr(off.course, "lecture_hours", 0) or 0)
        lab_hours = int(getattr(off.course, "lab_hours", 0) or 0)

        if lecture_hours > 0:
            meeting_keys.append((off.offering_id, "lecture"))
            facts.append(f"meeting({off.offering_id},lecture,{off.professor_id},{students},{section_key},0).")

            if getattr(off, "locked_lecture_room_id", None):
                facts.append(f"locked_room({off.offering_id},lecture,{int(off.locked_lecture_room_id)}).")
            if getattr(off, "locked_lecture_timeslot_id", None):
                facts.append(f"locked_ts({off.offering_id},lecture,{int(off.locked_lecture_timeslot_id)}).")

        if lab_hours > 0:
            meeting_keys.append((off.offering_id, "lab"))
            facts.append(f"meeting({off.offering_id},lab,{off.professor_id},{students},{section_key},0).")

            if getattr(off, "locked_lab_room_id", None):
                facts.append(f"locked_room({off.offering_id},lab,{int(off.locked_lab_room_id)}).")
            if getattr(off, "locked_lab_timeslot_id", None):
                facts.append(f"locked_ts({off.offering_id},lab,{int(off.locked_lab_timeslot_id)}).")

        if lecture_hours == 0 and lab_hours == 0:
            meeting_keys.append((off.offering_id, "lecture"))
            facts.append(f"meeting({off.offering_id},lecture,{off.professor_id},{students},{section_key},0).")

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

    program = "\n".join(
        facts
        + [
            "{ assign(O,M,T,R) : ts(T,_,_,_,_), room(R,_,_,_,_,_) } = 1 :- meeting(O,M,_,_,_,_).",
            # Symmetric overlap
            "overlap(T1,T2) :- overlap(T2,T1).",
            # Room/professor overlap conflicts (HC2/HC3)
            # IMPORTANT: also forbid same-timeslot collisions; overlap/2 only covers distinct timeslot pairs.
            ":- assign(O1,M1,T,R), assign(O2,M2,T,R), O1 != O2.",
            ":- assign(O,M1,T,R), assign(O,M2,T,R), M1 != M2.",
            ":- assign(O1,M1,T1,R), assign(O2,M2,T2,R), overlap(T1,T2).",
            ":- meeting(O1,M1,P,_,_,_), meeting(O2,M2,P,_,_,_), assign(O1,M1,T,_), assign(O2,M2,T,_), O1 != O2.",
            ":- meeting(O,M1,P,_,_,_), meeting(O,M2,P,_,_,_), assign(O,M1,T,_), assign(O,M2,T,_), M1 != M2.",
            ":- meeting(O1,M1,P,_,_,_), meeting(O2,M2,P,_,_,_), assign(O1,M1,T1,_), assign(O2,M2,T2,_), overlap(T1,T2).",
            # Capacity and lab compatibility (HC4/HC5)
            ":- meeting(O,M,_,S,_,_), room(R,C,_,_,_,_), assign(O,M,_,R), S > 0, S > C.",
            ":- meeting(O,lab,_,_,_,_), room(R,_,0,_,_,_), assign(O,lab,_,R).",
            # Duration (HC6)
            # NOTE: not enforced as a hard constraint in this ASP model because lecture_hours/lab_hours are stored
            # as total term contact hours in the current seed data.
            # Hard: forbidden timeslots (HC13)
            ":- meeting(O,M,P,_,_,_), assign(O,M,T,_), forbidden(P,T).",
            # Hard: fixed availability (treated as HC13)
            "has_fixed(P) :- fixed(P,_).",
            ":- meeting(O,M,P,_,_,_), assign(O,M,T,_), has_fixed(P), not fixed(P,T).",
            # Hard: course-timeslot restrictions if specified (HC16)
            ":- assign(O,M,T,_), allowed_ts(O,M,_), not allowed_ts(O,M,T).",
            # HC15/HC16: offering-level locked room/timeslot
            ":- locked_room(O,M,RL), assign(O,M,_,R), R != RL.",
            ":- locked_ts(O,M,TL), assign(O,M,T,_), T != TL.",
            # HC7: no three consecutive classes for professor
            ":- triple(T1,T2,T3), assign(O1,M1,T1,_), assign(O2,M2,T2,_), assign(O3,M3,T3,_), meeting(O1,M1,P,_,_,_), meeting(O2,M2,P,_,_,_), meeting(O3,M3,P,_,_,_).",
            # HC8: no three consecutive classes for section
            ":- triple(T1,T2,T3), assign(O1,M1,T1,_), assign(O2,M2,T2,_), assign(O3,M3,T3,_), meeting(O1,M1,_,_,S,_), meeting(O2,M2,_,_,S,_), meeting(O3,M3,_,_,S,_).",
            # HC9: no two consecutive labs (professor + section)
            ":- adj(T1,T2), assign(O1,lab,T1,_), assign(O2,lab,T2,_), meeting(O1,lab,P,_,_,_), meeting(O2,lab,P,_,_,_).",
            ":- adj(T1,T2), assign(O1,lab,T1,_), assign(O2,lab,T2,_), meeting(O1,lab,_,_,S,_), meeting(O2,lab,_,_,S,_).",
            # SC1: professor preferred timeslots
            ":~ assign(O,M,T,_), meeting(O,M,P,_,_,_), pref(P,_), not pref(P,T). [10@1,O,M,T]",
            # SC3: custodian availability (only when room has custodian)
            "cust_bad(R,T) :- room(R,_,_,1,CS,CE), ts(T,_,ST,ET,_), ST < CS.",
            "cust_bad(R,T) :- room(R,_,_,1,CS,CE), ts(T,_,ST,ET,_), ET > CE.",
            ":~ assign(_,_,T,R), cust_bad(R,T). [10@1,R,T]",
            "#show assign/4.",
        ]
    )

    ctl = clingo.Control(["--warn=none"])
    ctl.add("base", [], program)
    ctl.ground([("base", [])])

    model_atoms: list[tuple[int, str, int, int]] = []

    def _on_model(m: "clingo.Model"):
        nonlocal model_atoms
        syms = m.symbols(shown=True)
        model_atoms = []
        for s in syms:
            if s.name != "assign" or len(s.arguments) != 4:
                continue
            off_id = int(s.arguments[0].number)
            mtype = str(s.arguments[1])
            ts_id = int(s.arguments[2].number)
            room_id = int(s.arguments[3].number)
            model_atoms.append((off_id, mtype, ts_id, room_id))

    result = ctl.solve(on_model=_on_model)
    if not getattr(result, "satisfiable", False) or not model_atoms:
        solver_run.status = "failed"
        solver_run.error_message = "ASP solver produced no satisfiable schedule for the given inputs."
        db.commit()
        db.refresh(solver_run)
        return solver_run

    validator = ScheduleValidator(db)
    total_violations = 0
    total_penalty = 0

    timeslot_by_id = {ts.timeslot_id: ts for ts in timeslots}
    room_by_id = {r.room_id: r for r in rooms}

    created: list[models.GeneratedSchedule] = []

    for off_id, mtype, ts_id, room_id in model_atoms:
        ts = timeslot_by_id.get(ts_id)
        room = room_by_id.get(room_id)
        if not ts or not room:
            continue

        sched = models.GeneratedSchedule(
            offering_id=off_id,
            room_id=room_id,
            day_of_week=ts.day_of_week,
            start_time=ts.start_time,
            end_time=ts.end_time,
            timeslot_id=ts_id,
            meeting_type=mtype,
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
        # Remove invalid schedules (cascades to schedule_violations)
        db.query(models.GeneratedSchedule).filter(models.GeneratedSchedule.solver_run_id == solver_run.solver_run_id).delete(synchronize_session=False)
        solver_run.status = "failed"
        solver_run.error_message = f"Invalid schedule: {hard_count} hard constraint violation(s) detected. Schedules were discarded."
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
    
    # Update status to running
    solver_run.status = "running"
    db.commit()
    
    try:
        # Collect all required data
        offerings = _query_offerings_for_term(db, academic_year=academic_year, semester=semester)

        if not offerings:
            available_years = [y for (y,) in db.query(models.CourseOffering.academic_year).distinct().order_by(models.CourseOffering.academic_year).all()]
            hint = f" Available academic_year values in course_offerings: {available_years}" if available_years else ""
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
            )
        elif solver_type == "asp":
            # Use a DB-driven ASP solver so produced schedules map to real DB IDs.
            return _run_asp_solver_from_db(
                db,
                academic_year=academic_year,
                semester=semester,
                solver_run=solver_run,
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
    except Exception as e:
        solver_run.status = "failed"
        solver_run.error_message = f"{type(e).__name__}: {e}" if str(e) else f"{type(e).__name__}"
        db.commit()
        
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Solver execution failed: {solver_run.error_message}"
        )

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
    """Delete a solver run and all its generated schedules"""
    run = db.query(models.SolverRun).filter(
        models.SolverRun.solver_run_id == solver_run_id
    ).first()
    
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Solver run with id {solver_run_id} not found"
        )
    
    # Delete will cascade to schedules and violations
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
