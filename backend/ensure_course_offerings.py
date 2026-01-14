"""Ensure every course has at least one CourseOffering for a term.

This is a data-repair utility. The scheduler operates on `course_offerings` for a
specific academic year + semester, so any `courses` without an offering for that
term cannot be scheduled.

Default behavior:
- If --academic-year/--semester are omitted, infer the *latest* term that already
  exists in `course_offerings`.
- For each course missing an offering for that term, create a single offering:
  - department_id: prefer the course's primary department (course_departments.is_primary)
  - section_id: defaults to "A"
  - professor_id: NULL (unassigned)

Examples (repo root):
  python backend/ensure_course_offerings.py --academic-year 2025 --semester 1
  python backend/ensure_course_offerings.py --dry-run

Docker:
  docker compose exec backend python ensure_course_offerings.py --dry-run
"""

from __future__ import annotations

import argparse

from app.utils.ensure_course_offerings import ensure_course_offerings


def main() -> int:
    parser = argparse.ArgumentParser(description="Ensure every course has a course offering for a term")
    parser.add_argument("--academic-year", type=int, default=None, help="Academic year (e.g., 2025). If omitted, inferred.")
    parser.add_argument("--semester", type=int, default=None, help="Semester number (1 or 2). If omitted, inferred.")
    parser.add_argument("--section-id", default="A", help="Section ID to use when creating offerings (default: A)")
    parser.add_argument("--dry-run", action="store_true")

    args = parser.parse_args()

    return ensure_course_offerings(
        academic_year=args.academic_year,
        semester=args.semester,
        section_id=str(args.section_id),
        dry_run=bool(args.dry_run),
    )


if __name__ == "__main__":
    raise SystemExit(main())
