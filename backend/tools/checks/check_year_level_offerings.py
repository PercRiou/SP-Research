"""Check offerings distribution by department/year/section.

This helps diagnose solver infeasibility caused by too many offerings/sections.

Examples (repo root):
  python backend/tools/checks/check_year_level_offerings.py
  python backend/tools/checks/check_year_level_offerings.py --academic-year 2025 --semester 1
  python backend/tools/checks/check_year_level_offerings.py --department-code ECE

Docker/local MySQL notes:
- If you use docker-compose, host MySQL is typically on localhost:3307.
  Set env vars before running:
	$env:DB_HOST='localhost'; $env:DB_PORT='3307'
"""

from __future__ import annotations

import argparse
import os
import sys
from collections import defaultdict

from sqlalchemy import func

# Allow running this file from the repo root by ensuring `backend/` is on sys.path.
_HERE = os.path.dirname(__file__)
_BACKEND_ROOT = os.path.abspath(os.path.join(_HERE, "..", ".."))
if _BACKEND_ROOT not in sys.path:
	sys.path.insert(0, _BACKEND_ROOT)

from app.database import get_db_session
from app import models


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


def main() -> int:
	parser = argparse.ArgumentParser()
	parser.add_argument("--academic-year", type=int)
	parser.add_argument("--semester", type=int, choices=[1, 2])
	parser.add_argument("--department-code", type=str)
	args = parser.parse_args()

	with get_db_session() as db:
		inferred = _infer_latest_term(db)
		if inferred is None:
			raise SystemExit("No course_offerings found")

		ay = int(args.academic_year) if args.academic_year is not None else inferred[0]
		sem = int(args.semester) if args.semester is not None else inferred[1]

		dept_id: str | None = None
		if args.department_code:
			dept_id = _find_department_id(db, department_code=args.department_code)

		print(f"Term: AY={ay}, Sem={sem}")
		if dept_id:
			print(f"Department filter: {args.department_code} (department_id={dept_id})")

		base_q = (
			db.query(models.CourseOffering, models.Course)
			.join(models.Course, models.Course.course_id == models.CourseOffering.course_id)
			.filter(models.CourseOffering.academic_year == ay)
			.filter(models.CourseOffering.semester == sem)
		)
		if dept_id:
			base_q = base_q.filter(models.CourseOffering.department_id == str(dept_id))

		rows = base_q.all()
		if not rows:
			print("No offerings for filter.")
			return 0

		by_key: dict[tuple[str, int, str], int] = defaultdict(int)
		by_year_total: dict[tuple[str, int], int] = defaultdict(int)
		by_year_courses: dict[tuple[str, int], set[int]] = defaultdict(set)

		for off, course in rows:
			dept = str(off.department_id)
			yl = int(getattr(course, "year_level", 0) or 0)
			sec = str(getattr(off, "section_id", "") or "").strip().upper() or "(NONE)"
			by_key[(dept, yl, sec)] += 1
			by_year_total[(dept, yl)] += 1
			by_year_courses[(dept, yl)].add(int(off.course_id))

		print("\nOfferings per (dept, year_level, section_id):")
		for (dept, yl, sec), cnt in sorted(by_key.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2])):
			print(f"  {dept} Y{yl} {sec}: {cnt}")

		print("\nTotals per (dept, year_level):")
		for (dept, yl), off_cnt in sorted(by_year_total.items(), key=lambda kv: (kv[0][0], kv[0][1])):
			course_cnt = len(by_year_courses[(dept, yl)])
			print(f"  {dept} Y{yl}: offerings={off_cnt}, distinct_courses={course_cnt}")

	return 0


if __name__ == "__main__":
	raise SystemExit(main())

