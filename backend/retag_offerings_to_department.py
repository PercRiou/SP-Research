"""Retag course_offerings.department_id based on course_departments.

This fixes cases where a course is linked to a department (via course_departments)
but its offering for a term is tagged under a different department_id, causing it
to be "missing" from the department view in the Course Offerings page.

Examples:
  # Move Year 1, section 'A' offerings that belong to CPE (via course_departments)
  # but are currently tagged under another department_id.
  python backend/retag_offerings_to_department.py --academic-year 2025 --semester 1 --department-code CPE --year-level 1 --only-section A

  # Dry run first
  python backend/retag_offerings_to_department.py --academic-year 2025 --semester 1 --department-code CPE --year-level 1 --only-section A --dry-run
"""

from __future__ import annotations

import argparse

from sqlalchemy import func

from app.database import get_db_session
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

    row2 = (
        db.query(models.Department.department_id)
        .filter(func.upper(models.Department.department_id) == func.upper(code))
        .first()
    )
    if row2 is not None:
        return str(row2[0])

    raise SystemExit(f"Department not found for code/id: {department_code!r}")


def retag_offerings_to_department(
    *,
    academic_year: int,
    semester: int,
    department_code: str,
    year_level: int | None,
    only_section: str | None,
    dry_run: bool,
) -> int:
    if int(semester) not in (1, 2):
        raise SystemExit("semester must be 1 or 2")

    with get_db_session() as db:
        dept_id = _find_department_id(db, department_code=department_code)
        print(f"Target department: {department_code} (department_id={dept_id})")
        print(f"Term: AY={int(academic_year)}, Sem={int(semester)}")
        if year_level is not None:
            print(f"Year level filter: {int(year_level)}")
        if only_section is not None:
            print(f"Only section_id: {only_section}")

        # Courses linked to this dept via course_departments
        course_ids = [
            int(x)
            for (x,) in (
                db.query(models.CourseDepartment.course_id)
                .filter(models.CourseDepartment.department_id == dept_id)
                .distinct()
                .all()
            )
        ]
        if not course_ids:
            print("No course_departments entries found for this department.")
            return 0

        q = (
            db.query(models.CourseOffering, models.Course)
            .join(models.Course, models.Course.course_id == models.CourseOffering.course_id)
            .filter(models.CourseOffering.academic_year == int(academic_year))
            .filter(models.CourseOffering.semester == int(semester))
            .filter(models.CourseOffering.course_id.in_(course_ids))
            .filter(models.CourseOffering.department_id != dept_id)
        )
        if year_level is not None:
            q = q.filter(models.Course.year_level == int(year_level))
        if only_section is not None:
            q = q.filter(models.CourseOffering.section_id == str(only_section))

        rows = q.all()
        print("=")
        print(f"Offerings to retag: {len(rows)}")
        for off, course in rows[:50]:
            code = str(getattr(course, "course_code", "") or "")
            print(
                f"- offering_id={int(off.offering_id)} course={code} (course_id={int(off.course_id)}) "
                f"from department_id={off.department_id} section={off.section_id}"
            )
        if len(rows) > 50:
            print("... (truncated)")

        if dry_run:
            print("DRY RUN: no changes will be applied")
            return 0

        if not rows:
            print("No offerings to retag.")
            return 0

        for off, _course in rows:
            off.department_id = dept_id
            db.add(off)

        db.commit()
        print("Retag committed.")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Retag offerings to a department based on course_departments")
    parser.add_argument("--academic-year", type=int, required=True)
    parser.add_argument("--semester", type=int, required=True)
    parser.add_argument("--department-code", type=str, required=True)
    parser.add_argument("--year-level", type=int, default=None)
    parser.add_argument("--only-section", type=str, default=None)
    parser.add_argument("--dry-run", action="store_true")

    args = parser.parse_args()

    return retag_offerings_to_department(
        academic_year=int(args.academic_year),
        semester=int(args.semester),
        department_code=str(args.department_code),
        year_level=(int(args.year_level) if args.year_level is not None else None),
        only_section=(str(args.only_section) if args.only_section is not None else None),
        dry_run=bool(args.dry_run),
    )


if __name__ == "__main__":
    raise SystemExit(main())
