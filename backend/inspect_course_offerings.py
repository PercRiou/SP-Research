"""Inspect course offerings for a term/department/year level.

This is a diagnostic script to answer questions like:
- Why does CPE Year 1 show 16+ items when you expect 12?
- Which courses are missing from a department's offerings view?

Examples:
  python backend/inspect_course_offerings.py --academic-year 2025 --semester 1 --department-code CPE --year-level 1

Docker/local MySQL notes:
- If you're using docker-compose, host MySQL is typically on localhost:3307.
  Set env vars before running, e.g.:
    $env:DB_HOST='localhost'; $env:DB_PORT='3307'
"""

from __future__ import annotations

import argparse

from sqlalchemy import func

from app.database import SessionLocal
from app import models


def _find_department_id(db, *, department_code: str) -> str:
    code = department_code.strip()
    row = (
        db.query(models.Department.department_id, models.Department.department_code)
        .filter(func.upper(models.Department.department_code) == func.upper(code))
        .first()
    )
    if row is not None:
        return str(row[0])

    # Fallback: try matching by department_id.
    row2 = (
        db.query(models.Department.department_id)
        .filter(func.upper(models.Department.department_id) == func.upper(code))
        .first()
    )
    if row2 is not None:
        return str(row2[0])

    raise SystemExit(f"Department not found for code/id: {department_code!r}")


def inspect_offerings(*, academic_year: int, semester: int, department_code: str, year_level: int | None) -> int:
    db = SessionLocal()
    try:
        dept_id = _find_department_id(db, department_code=department_code)
        print(f"Department: {department_code} (department_id={dept_id})")
        print(f"Term: AY={academic_year}, Sem={semester}")
        if year_level is not None:
            print(f"Year level filter: {year_level}")

        # Offerings for the dept and term
        q = (
            db.query(
                models.CourseOffering.offering_id,
                models.CourseOffering.course_id,
                models.CourseOffering.section_id,
                models.CourseOffering.department_id,
                models.Course.course_code,
                models.Course.year_level,
            )
            .join(models.Course, models.Course.course_id == models.CourseOffering.course_id)
            .filter(models.CourseOffering.academic_year == academic_year)
            .filter(models.CourseOffering.semester == semester)
            .filter(models.CourseOffering.department_id == dept_id)
        )
        if year_level is not None:
            q = q.filter(models.Course.year_level == int(year_level))

        rows = q.all()
        print("=")
        print(f"Offerings matching filter: {len(rows)}")

        by_code: dict[str, list[str]] = {}
        for _oid, _cid, section_id, _dept, course_code, _yl in rows:
            code = str(course_code or "")
            by_code.setdefault(code, []).append(str(section_id or ""))

        distinct_courses = len(by_code)
        multi_section = {code: secs for code, secs in by_code.items() if len(secs) > 1}

        print(f"Distinct course codes in these offerings: {distinct_courses}")
        print(f"Courses with multiple sections (still counted as multiple offerings): {len(multi_section)}")
        if multi_section:
            for code in sorted(multi_section.keys()):
                print(f"- {code}: sections={sorted(multi_section[code])}")

        if distinct_courses:
            print("\nCourse codes (distinct):")
            for code in sorted(by_code.keys()):
                print(f"- {code}")

        # Courses associated with dept (course_departments) that do NOT appear under dept offerings
        cd_q = (
            db.query(models.CourseDepartment.course_id)
            .filter(models.CourseDepartment.department_id == dept_id)
            .distinct()
        )
        cd_course_ids = {int(x) for (x,) in cd_q.all()}

        offered_course_ids = {int(cid) for (_oid, cid, _sec, _dept, _code, _yl) in rows}

        missing_ids = sorted(cd_course_ids - offered_course_ids)
        if missing_ids:
            print("\nPotentially 'missing' from department view:")
            print(
                "These courses are linked to the department via course_departments, "
                "but their course_offerings for this term are not under this department_id (or don't exist)."
            )
            m_q = (
                db.query(models.Course.course_id, models.Course.course_code, models.Course.year_level)
                .filter(models.Course.course_id.in_(missing_ids))
                .order_by(models.Course.year_level.asc(), models.Course.course_code.asc())
            )
            if year_level is not None:
                m_q = m_q.filter(models.Course.year_level == int(year_level))
            miss_rows = m_q.all()
            for cid, code, yl in miss_rows:
                print(f"- {code} (course_id={cid}, year_level={yl})")

            # Show their actual offering department_id(s) for the term (if any)
            o2 = (
                db.query(models.CourseOffering.course_id, models.CourseOffering.department_id, models.CourseOffering.section_id)
                .filter(models.CourseOffering.academic_year == academic_year)
                .filter(models.CourseOffering.semester == semester)
                .filter(models.CourseOffering.course_id.in_([int(r[0]) for r in miss_rows]))
                .order_by(models.CourseOffering.course_id.asc(), models.CourseOffering.section_id.asc())
                .all()
            )
            if o2:
                print("\nOfferings for those courses (term) with their department_id:")
                for cid, dep, sec in o2:
                    print(f"- course_id={cid}: department_id={dep} section={sec}")

        return 0
    finally:
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect course offerings for a department/year/term")
    parser.add_argument("--academic-year", type=int, required=True)
    parser.add_argument("--semester", type=int, required=True)
    parser.add_argument("--department-code", type=str, required=True)
    parser.add_argument("--year-level", type=int, default=None)

    args = parser.parse_args()

    if int(args.semester) not in (1, 2):
        raise SystemExit("semester must be 1 or 2")

    return inspect_offerings(
        academic_year=int(args.academic_year),
        semester=int(args.semester),
        department_code=str(args.department_code),
        year_level=(int(args.year_level) if args.year_level is not None else None),
    )


if __name__ == "__main__":
    raise SystemExit(main())
