"""Auto-assign professors to unassigned course offerings for a term.

This is a data-repair utility for filling professor_id on course_offerings where it is NULL.

Heuristic (conservative):
- Only assigns when offering.professor_id is NULL (unless --overwrite).
- Eligible professors are:
  - Professors in offering.department_id, OR
  - Professors whose department is included in course_departments for the course (cross-dept allowed)
- Tries to keep each professor within max_teaching_units by using course.pay_units (fallback course.units).
- Chooses the eligible professor with the lowest current assigned load.
- Sets is_professor_locked = True for assigned offerings (so it stays assigned unless edited).

Examples (repo root):
  # Dry-run for latest term inferred from course_offerings
  python backend/auto_assign_professors.py --dry-run

  # Apply for a specific term
  python backend/auto_assign_professors.py --academic-year 2025 --semester 1 --apply

  # Only for one department
  python backend/auto_assign_professors.py --academic-year 2025 --semester 1 --department-code CPE --apply

Docker/local MySQL notes:
- If you use docker-compose, host MySQL is typically on localhost:3307.
  Set env vars before running:
    $env:DB_HOST='localhost'; $env:DB_PORT='3307'
"""

from __future__ import annotations

import argparse
from collections import defaultdict

from sqlalchemy import func

from app.database import get_db_session
from app import models


def _find_department_id(db, *, department_code: str) -> str:
    code = str(department_code or "").strip()
    row = (
        db.query(models.Department.department_id, models.Department.department_code)
        .filter(func.upper(models.Department.department_code) == func.upper(code))
        .first()
    )
    if row is not None:
        return str(row[0])

    row2 = (
        db.query(models.Department.department_id)
        .filter(func.upper(models.Department.department_id) == func.upper(code))
        .first()
    )
    if row2 is not None:
        return str(row2[0])

    raise SystemExit(f"Department not found for code/id: {department_code!r}")


def _infer_latest_term(db) -> tuple[int, int] | None:
    row = (
        db.query(models.CourseOffering.academic_year, models.CourseOffering.semester)
        .order_by(models.CourseOffering.academic_year.desc(), models.CourseOffering.semester.desc())
        .first()
    )
    if not row:
        return None
    ay, sem = row
    if ay is None or sem is None:
        return None
    return int(ay), int(sem)


def _course_load_units(course: models.Course | None) -> int:
    if not course:
        return 3
    pay = getattr(course, "pay_units", None)
    units = getattr(course, "units", None)
    try:
        if pay is not None:
            return int(pay)
    except Exception:
        pass
    try:
        if units is not None:
            return int(units)
    except Exception:
        pass
    return 3


def auto_assign_professors(
    *,
    academic_year: int | None,
    semester: int | None,
    department_code: str | None,
    overwrite: bool,
    apply: bool,
) -> int:
    with get_db_session() as db:
        inferred = _infer_latest_term(db)
        if inferred is None:
            raise SystemExit("No course_offerings found; cannot infer a term")

        ay = int(academic_year) if academic_year is not None else inferred[0]
        sem = int(semester) if semester is not None else inferred[1]
        if sem not in (1, 2):
            raise SystemExit("semester must be 1 or 2")

        dept_id: str | None = None
        if department_code:
            dept_id = _find_department_id(db, department_code=department_code)

        print(f"Term: AY={ay}, Sem={sem}")
        if dept_id:
            print(f"Department filter: {department_code} (department_id={dept_id})")

        # Preload professors (optionally filtered)
        prof_q = db.query(models.Professor)
        if dept_id:
            prof_q = prof_q.filter(models.Professor.department_id == str(dept_id))
        professors = prof_q.all()
        if not professors:
            print("No professors found for filter; nothing to assign.")
            return 0

        prof_by_dept: dict[str, list[models.Professor]] = defaultdict(list)
        prof_capacity: dict[int, int] = {}
        for p in professors:
            prof_by_dept[str(p.department_id)].append(p)
            try:
                prof_capacity[int(p.professor_id)] = int(getattr(p, "max_teaching_units", 0) or 0)
            except Exception:
                prof_capacity[int(p.professor_id)] = 0

        # Current loads for this term
        load_by_prof: dict[int, int] = defaultdict(int)
        assigned_q = (
            db.query(models.CourseOffering, models.Course)
            .join(models.Course, models.Course.course_id == models.CourseOffering.course_id)
            .filter(models.CourseOffering.academic_year == ay)
            .filter(models.CourseOffering.semester == sem)
            .filter(models.CourseOffering.professor_id.isnot(None))
        )
        if dept_id:
            assigned_q = assigned_q.filter(models.CourseOffering.department_id == str(dept_id))

        for off, course in assigned_q.all():
            pid = int(off.professor_id)
            load_by_prof[pid] += _course_load_units(course)

        # Offerings to assign
        off_q = (
            db.query(models.CourseOffering, models.Course)
            .join(models.Course, models.Course.course_id == models.CourseOffering.course_id)
            .filter(models.CourseOffering.academic_year == ay)
            .filter(models.CourseOffering.semester == sem)
        )
        if dept_id:
            off_q = off_q.filter(models.CourseOffering.department_id == str(dept_id))
        if not overwrite:
            off_q = off_q.filter(models.CourseOffering.professor_id.is_(None))

        rows = off_q.all()
        if not rows:
            print("No offerings matched the filter.")
            return 0

        # Preload course_departments for eligibility
        course_depts: dict[int, set[str]] = defaultdict(set)
        cd_rows = db.query(models.CourseDepartment.course_id, models.CourseDepartment.department_id).all()
        for cid, did in cd_rows:
            course_depts[int(cid)].add(str(did))

        assigned = 0
        skipped_no_eligible = 0
        skipped_capacity = 0

        for off, course in rows:
            if (off.professor_id is not None) and not overwrite:
                continue

            offering_dept = str(off.department_id)
            allowed_depts = set(course_depts.get(int(off.course_id), set()))
            if offering_dept:
                allowed_depts.add(offering_dept)

            eligible: list[models.Professor] = []
            # Prefer same department
            eligible.extend(prof_by_dept.get(offering_dept, []))
            # Allow cross-dept if professor dept is mapped to course
            for did in allowed_depts:
                if did == offering_dept:
                    continue
                eligible.extend(prof_by_dept.get(did, []))

            # De-dupe
            seen: set[int] = set()
            eligible = [p for p in eligible if not (int(p.professor_id) in seen or seen.add(int(p.professor_id)))]

            if not eligible:
                skipped_no_eligible += 1
                continue

            cost = _course_load_units(course)

            # Pick lowest-load professor who has capacity
            best_pid: int | None = None
            best_load: int | None = None
            for p in eligible:
                pid = int(p.professor_id)
                cap = int(prof_capacity.get(pid, 0) or 0)
                cur = int(load_by_prof.get(pid, 0) or 0)
                if cap > 0 and cur + cost > cap:
                    continue
                if best_load is None or cur < best_load:
                    best_load = cur
                    best_pid = pid

            if best_pid is None:
                skipped_capacity += 1
                continue

            if apply:
                off.professor_id = int(best_pid)
                off.is_professor_locked = True
                db.add(off)
            load_by_prof[int(best_pid)] += cost
            assigned += 1

        if apply and assigned > 0:
            db.commit()

        print("=")
        print(f"Offerings considered: {len(rows)}")
        print(f"Assigned professors: {assigned}")
        print(f"Skipped (no eligible professors): {skipped_no_eligible}")
        print(f"Skipped (capacity exceeded): {skipped_capacity}")
        if not apply:
            print("DRY RUN: no changes were applied (use --apply to commit).")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Auto-assign professors to unassigned course_offerings")
    parser.add_argument("--academic-year", type=int, default=None)
    parser.add_argument("--semester", type=int, default=None)
    parser.add_argument("--department-code", type=str, default=None)
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing professor_id values")

    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="Commit changes")
    mode.add_argument("--dry-run", action="store_true", help="Preview changes (default)")

    args = parser.parse_args()

    apply = bool(args.apply)
    if not args.apply and not args.dry_run:
        apply = False

    return auto_assign_professors(
        academic_year=(int(args.academic_year) if args.academic_year is not None else None),
        semester=(int(args.semester) if args.semester is not None else None),
        department_code=(str(args.department_code) if args.department_code else None),
        overwrite=bool(args.overwrite),
        apply=apply,
    )


if __name__ == "__main__":
    raise SystemExit(main())
