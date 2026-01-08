"""Update a course offering's professor assignment.

Why this exists:
- The solver prints professor names from `course_offerings.professor_id`.
- If you change a professor's name, or you edit the wrong DB/port, the solver output won't change.
- This script lets you precisely update the offering that the solver uses.

Examples (host Python talking to Docker MySQL on localhost:3307):
  $env:DB_HOST='localhost'; $env:DB_PORT='3307'; $env:DB_USER='root'; $env:DB_PASSWORD='password'; $env:DB_NAME='scheduling_system'
  python backend/update_offering_professor.py --academic-year 2025 --semester 1 --course-code NSCS101 --section-id ECE1A --professor-id 20

Dry run:
  python backend/update_offering_professor.py ... --dry-run
"""

from __future__ import annotations

import argparse

from app.database import get_db_session
from app import models


def main() -> int:
    parser = argparse.ArgumentParser(description="Update offering professor for a specific term/course/section")
    parser.add_argument("--academic-year", type=int, required=True)
    parser.add_argument("--semester", type=int, required=True, choices=[1, 2])
    parser.add_argument("--course-code", type=str, required=True)
    parser.add_argument("--section-id", type=str, required=True)
    parser.add_argument("--professor-id", type=int, required=True)
    parser.add_argument("--dry-run", action="store_true")

    args = parser.parse_args()

    course_code = str(args.course_code).strip()
    section_id = str(args.section_id).strip()

    with get_db_session() as db:
        course = db.query(models.Course).filter(models.Course.course_code == course_code).first()
        if not course:
            raise SystemExit(f"Course not found: course_code={course_code}")

        offering = (
            db.query(models.CourseOffering)
            .filter(
                models.CourseOffering.course_id == course.course_id,
                models.CourseOffering.academic_year == int(args.academic_year),
                models.CourseOffering.semester == int(args.semester),
                models.CourseOffering.section_id == section_id,
            )
            .first()
        )
        if not offering:
            raise SystemExit(
                f"Offering not found for course_code={course_code} AY={args.academic_year} Sem={args.semester} section_id={section_id}"
            )

        professor = db.query(models.Professor).filter(models.Professor.professor_id == int(args.professor_id)).first()
        if not professor:
            raise SystemExit(f"Professor not found: professor_id={args.professor_id}")

        before_prof = offering.professor
        before_name = (
            f"{before_prof.first_name} {before_prof.last_name}".strip() if before_prof is not None else "(none)"
        )
        after_name = f"{professor.first_name} {professor.last_name}".strip()

        print(
            "Target offering:",
            {
                "offering_id": offering.offering_id,
                "course_code": course.course_code,
                "section_id": offering.section_id,
                "academic_year": offering.academic_year,
                "semester": offering.semester,
                "before_professor_id": offering.professor_id,
                "before_professor_name": before_name,
                "after_professor_id": professor.professor_id,
                "after_professor_name": after_name,
                "is_professor_locked": bool(getattr(offering, "is_professor_locked", True)),
                "department_id": offering.department_id,
            },
        )

        if args.dry_run:
            print("DRY RUN: not applying changes")
            return 0

        offering.professor_id = professor.professor_id
        db.add(offering)
        db.commit()

        print("Update committed.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
