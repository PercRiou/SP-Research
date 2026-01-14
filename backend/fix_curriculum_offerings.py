"""Fix curriculum-aligned CourseOfferings + assign professors.

Goals:
- Ensure courses referenced by curriculum exist (optional).
- Ensure course_departments includes department for curriculum courses.
- Ensure each curriculum course has an offering for (academic_year, semester, department).
- Fix common cause of confusing UI:
  - Course exists in offerings but course_departments mapping is missing.
  - Courses appear in both semesters (making Sem 1/2 identical).
- Assign professors based on curriculum teacher names when possible.

This script is conservative by default:
- It will NOT create missing courses unless --create-missing-courses is provided.
- It will NOT overwrite existing professor assignments unless --overwrite-professors is provided.
- It will NOT delete offerings; it will only create or update.

Examples (repo root):
  python backend/fix_curriculum_offerings.py --department-code CPE --curriculum-file "cpe_ece_department/new cpe curriculum.csv" --dry-run
  python backend/fix_curriculum_offerings.py --department-code CPE --curriculum-file "cpe_ece_department/new cpe curriculum.csv" --apply

Docker:
  docker compose exec backend python fix_curriculum_offerings.py --department-code CPE --curriculum-file "cpe_ece_department/new cpe curriculum.csv" --apply

Notes:
- Semester column values like "1st"/"2nd" are mapped to 1/2.
- Teacher column names vary across CSVs ("Teacher Name", "Professor Name").
"""

from __future__ import annotations

import argparse
import csv
import re
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func

from app.database import get_db_session
from app import models


@dataclass(frozen=True)
class CurriculumRow:
    course_code: str
    course_name: str | None
    year_level: int | None
    academic_year: int | None
    semester: int | None
    teacher_raw: str | None


def _is_track_placeholder(course_code: str) -> bool:
    cc = _norm_spaces(str(course_code or "")).upper()
    return cc.startswith("TRACK")


def _resolve_course_code_for_department(*, department_code: str, row: CurriculumRow) -> str | None:
    """Resolve curriculum row course code into a concrete DB Course.course_code.

    Some curriculum CSVs use placeholders in the "Course Code" column for tracks/electives
    (e.g., "Track A/B"). In our DB these are represented as synthetic course codes like
    CPEPE1Y3S1, etc.
    """

    raw = _norm_spaces(str(row.course_code or ""))
    if not raw:
        return None

    if not _is_track_placeholder(raw):
        return raw

    dept = _norm_spaces(department_code).upper()
    name = _norm_spaces(str(row.course_name or ""))
    sem = row.semester
    yl = row.year_level

    m = re.search(r"\bPROFESSIONAL\s+ELECTIVE\s*(\d+)\b", name.upper())
    if dept == "CPE" and m and sem in (1, 2) and yl in (3, 4):
        n = int(m.group(1))
        if n == 1 and yl == 3 and sem == 1:
            return "CPEPE1Y3S1"
        if n == 2 and yl == 3 and sem == 2:
            return "CPEPE2Y3S2"
        if n == 3 and yl == 4 and sem == 1:
            return "CPEPE3Y4S1"
        if n == 4 and yl == 4 and sem == 2:
            return "CPEPE4Y4S2"

    # Unknown/unsupported placeholder.
    return None


def _norm_spaces(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def _choose_non_conflicting_section_id(
    *,
    db,
    course_id: int,
    academic_year: int,
    semester: int,
    preferred_section_id: str,
    department_code: str,
) -> str:
    """Pick a section_id that does not violate unique_offering.

    The DB enforces uniqueness on (course_id, academic_year, semester, section_id)
    WITHOUT department_id. For shared courses offered by multiple departments,
    we must pick distinct section_id values (e.g., "A" vs "ACPE").
    """

    preferred = _norm_spaces(preferred_section_id) or "A"
    dept = _norm_spaces(department_code).upper()

    def exists(section_id: str) -> bool:
        return (
            db.query(models.CourseOffering.offering_id)
            .filter(models.CourseOffering.course_id == int(course_id))
            .filter(models.CourseOffering.academic_year == int(academic_year))
            .filter(models.CourseOffering.semester == int(semester))
            .filter(models.CourseOffering.section_id == str(section_id))
            .first()
            is not None
        )

    if not exists(preferred):
        return preferred

    # Try a few short, stable variants that fit within section_id (VARCHAR(10)).
    candidates: list[str] = []
    if dept:
        candidates.append(f"{preferred}{dept}")
        candidates.append(f"{preferred}-{dept}")
        candidates.append(f"{dept}{preferred}")

    for i in range(1, 10):
        candidates.append(f"{preferred}{i}")

    for c in candidates:
        c2 = _norm_spaces(c)
        if c2 and len(c2) <= 10 and not exists(c2):
            return c2

    # As a last resort, truncate a deterministic variant.
    fallback = _norm_spaces(f"{preferred}{dept}")[:10] or "A"
    if not exists(fallback):
        return fallback

    raise RuntimeError(
        f"Could not find non-conflicting section_id for course_id={course_id} AY={academic_year} S={semester} preferred={preferred!r} dept={dept!r}"
    )


def _parse_semester(value: str | None) -> int | None:
    v = _norm_spaces(str(value or "")).lower()
    if not v:
        return None
    if v in {"1", "1st", "first", "first sem", "first semester", "sem1", "s1"}:
        return 1
    if v in {"2", "2nd", "second", "second sem", "second semester", "sem2", "s2"}:
        return 2
    # Some files use "1st"/"2nd" but as "1st" and "2nd" already handled.
    return None


def _parse_year_level(value: str | None) -> int | None:
    v = _norm_spaces(str(value or "")).lower()
    if not v:
        return None
    # Accept "1", "1st Year", "2nd Year", etc.
    m = re.search(r"\b(\d)\b", v)
    if m:
        try:
            return int(m.group(1))
        except Exception:
            return None
    # Accept "1st" / "2nd" / "3rd" / "4th"
    m2 = re.search(r"\b(1st|2nd|3rd|4th)\b", v)
    if m2:
        return {"1st": 1, "2nd": 2, "3rd": 3, "4th": 4}.get(m2.group(1))
    return None


def _pick_column(row: dict[str, str], *names: str) -> str | None:
    for n in names:
        if n in row and _norm_spaces(row[n]):
            return row[n]
    return None


def _load_curriculum_rows(csv_path: Path) -> list[CurriculumRow]:
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        out: list[CurriculumRow] = []
        for r in reader:
            course_code = _norm_spaces(_pick_column(r, "Course Code", "course_code") or "")
            if not course_code:
                continue

            course_name = _pick_column(r, "Course Name", "course_name")
            year_level_raw = _pick_column(r, "Year Level", "year_level")
            year_level = _parse_year_level(year_level_raw)

            academic_year_raw = _pick_column(r, "Curriculum version", "curriculum version", "Academic Year", "academic_year")
            academic_year: int | None = None
            if academic_year_raw is not None and _norm_spaces(academic_year_raw):
                try:
                    academic_year = int(float(_norm_spaces(academic_year_raw)))
                except Exception:
                    academic_year = None

            semester_raw = _pick_column(r, "Semester", "semester")
            semester = _parse_semester(semester_raw)

            teacher = _pick_column(r, "Teacher Name", "Professor Name", "Teacher", "Professor")

            out.append(
                CurriculumRow(
                    course_code=course_code,
                    course_name=_norm_spaces(course_name) if course_name else None,
                    year_level=year_level,
                    academic_year=academic_year,
                    semester=semester,
                    teacher_raw=_norm_spaces(teacher) if teacher else None,
                )
            )
        return out


def _find_department_id(db, *, department_code: str) -> str:
    code = _norm_spaces(department_code)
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


def _normalize_person_token(value: str) -> str:
    v = value.upper()
    v = re.sub(r"[^A-Z ]+", " ", v)
    v = re.sub(r"\s+", " ", v).strip()
    return v


def _split_teacher_candidates(raw: str | None) -> list[str]:
    if not raw:
        return []
    v = _norm_spaces(raw)
    if not v or v in {"-", "(missing)", "missing"}:
        return []
    # Common separators in your files: "/", ";"
    parts = re.split(r"\s*/\s*|\s*;\s*", v)
    cleaned = []
    for p in parts:
        p2 = _norm_spaces(p)
        if not p2 or p2 in {"-", "(missing)", "missing"}:
            continue
        cleaned.append(p2)
    return cleaned


def _parse_last_first(name: str) -> tuple[str | None, str | None]:
    # Handles "LAST, FIRST" and "FIRST LAST" (best-effort)
    n = _norm_spaces(name)
    if "," in n:
        last, first = n.split(",", 1)
        return _norm_spaces(last) or None, _norm_spaces(first) or None
    toks = _normalize_person_token(n).split(" ")
    if len(toks) >= 2:
        # assume last token is last name
        return toks[-1], " ".join(toks[:-1])
    return None, None


def _find_professor_id(db, *, teacher_raw: str | None, department_id: str) -> int | None:
    candidates = _split_teacher_candidates(teacher_raw)
    if not candidates:
        return None

    profs = (
        db.query(models.Professor.professor_id, models.Professor.first_name, models.Professor.last_name)
        .filter(models.Professor.department_id == str(department_id))
        .all()
    )
    if not profs:
        return None

    # Build lookup by normalized last + first
    by_key: dict[str, int] = {}
    for pid, first, last in profs:
        key = f"{_normalize_person_token(str(last or ''))}|{_normalize_person_token(str(first or ''))}"
        by_key[key] = int(pid)

    # Try each candidate in order; pick the first match.
    for c in candidates:
        last, first = _parse_last_first(c)
        if not last:
            continue
        last_n = _normalize_person_token(last)
        first_n = _normalize_person_token(first or "")

        # Exact match first
        if first_n:
            key = f"{last_n}|{first_n}"
            if key in by_key:
                return by_key[key]

        # Fuzzy: match last name, and first name prefix/initial
        for key, pid in by_key.items():
            k_last, k_first = key.split("|", 1)
            if k_last != last_n:
                continue
            if not first_n:
                return pid
            if k_first.startswith(first_n) or first_n.startswith(k_first):
                return pid
            if len(first_n) >= 1 and k_first.startswith(first_n[0]):
                return pid

    return None


def fix_curriculum_offerings(
    *,
    department_code: str,
    curriculum_file: str,
    academic_year: int | None,
    overwrite_professors: bool,
    create_missing_courses: bool,
    delete_offerings_not_in_curriculum: bool,
    apply: bool,
) -> int:
    csv_path = Path(curriculum_file)
    if not csv_path.exists():
        raise SystemExit(f"Curriculum file not found: {curriculum_file}")

    rows = _load_curriculum_rows(csv_path)
    if not rows:
        print("No curriculum rows found.")
        return 0

    with get_db_session() as db:
        dept_id = _find_department_id(db, department_code=department_code)
        print(f"Department: {department_code} (department_id={dept_id})")

        # Build the target curriculum course-code sets we expect to be offered.
        # Keyed by (effective_academic_year, semester).
        #
        # NOTE: If --academic-year is provided, we treat the curriculum CSV as defining
        # what should be offered in that term regardless of the CSV's curriculum version.
        curriculum_codes_by_term: dict[tuple[int, int], set[str]] = {}
        for r in rows:
            target_year = int(academic_year) if academic_year is not None else (int(r.academic_year) if r.academic_year is not None else None)
            if target_year is None:
                continue
            if r.semester not in (1, 2):
                continue
            resolved = _resolve_course_code_for_department(department_code=department_code, row=r)
            if not resolved:
                continue
            code = _norm_spaces(str(resolved)).upper()
            if not code:
                continue
            curriculum_codes_by_term.setdefault((int(target_year), int(r.semester)), set()).add(code)

        created_cd = 0
        created_offerings = 0
        updated_offerings = 0
        missing_courses: list[str] = []
        assigned_professors = 0
        skipped_professors = 0
        deleted_offerings = 0

        for r in rows:
            target_year = int(academic_year) if academic_year is not None else (int(r.academic_year) if r.academic_year is not None else None)
            if target_year is None:
                continue
            if r.semester not in (1, 2):
                continue

            resolved_code = _resolve_course_code_for_department(department_code=department_code, row=r)
            if not resolved_code:
                # Skip track placeholders we cannot map.
                continue

            course = (
                db.query(models.Course)
                .filter(func.upper(models.Course.course_code) == func.upper(str(resolved_code)))
                .first()
            )
            if not course:
                missing_courses.append(str(resolved_code))
                if not create_missing_courses:
                    continue

                # Minimal course creation; avoids guessing hours if not provided.
                if r.year_level is None or r.course_name is None:
                    continue

                course = models.Course(
                    course_code=str(resolved_code),
                    course_name=str(r.course_name),
                    year_level=int(r.year_level),
                    is_lab=False,
                    units=3,
                    pay_units=3,
                    lecture_hours=3,
                    lab_hours=0,
                    description=None,
                )
                if apply:
                    db.add(course)
                    db.commit()
                    db.refresh(course)

            # Ensure course_departments mapping exists
            cd = (
                db.query(models.CourseDepartment)
                .filter(models.CourseDepartment.course_id == int(course.course_id))
                .filter(models.CourseDepartment.department_id == str(dept_id))
                .first()
            )
            if not cd:
                cd = models.CourseDepartment(course_id=int(course.course_id), department_id=str(dept_id), is_primary=False)
                created_cd += 1
                if apply:
                    db.add(cd)
                    db.commit()

            # Ensure offering exists in the curriculum term.
            offering = (
                db.query(models.CourseOffering)
                .filter(models.CourseOffering.course_id == int(course.course_id))
                .filter(models.CourseOffering.department_id == str(dept_id))
                .filter(models.CourseOffering.academic_year == int(target_year))
                .filter(models.CourseOffering.semester == int(r.semester))
                .order_by(models.CourseOffering.section_id.asc())
                .first()
            )

            if not offering:
                # If the course exists in the other semester for the same year+dept, move section A if possible.
                other = (
                    db.query(models.CourseOffering)
                    .filter(models.CourseOffering.course_id == int(course.course_id))
                    .filter(models.CourseOffering.department_id == str(dept_id))
                    .filter(models.CourseOffering.academic_year == int(target_year))
                    .filter(models.CourseOffering.semester != int(r.semester))
                    .order_by(models.CourseOffering.offering_id.asc())
                    .first()
                )

                if other is not None:
                    offering = other
                    offering.semester = int(r.semester)

                    # Ensure the move doesn't collide with an existing offering that shares the same
                    # (course_id, year, semester, section_id) across departments.
                    collides = (
                        db.query(models.CourseOffering.offering_id)
                        .filter(models.CourseOffering.course_id == int(offering.course_id))
                        .filter(models.CourseOffering.academic_year == int(offering.academic_year))
                        .filter(models.CourseOffering.semester == int(offering.semester))
                        .filter(models.CourseOffering.section_id == str(offering.section_id))
                        .filter(models.CourseOffering.offering_id != int(offering.offering_id))
                        .first()
                        is not None
                    )
                    if collides:
                        offering.section_id = _choose_non_conflicting_section_id(
                            db=db,
                            course_id=int(offering.course_id),
                            academic_year=int(offering.academic_year),
                            semester=int(offering.semester),
                            preferred_section_id=str(offering.section_id),
                            department_code=str(department_code),
                        )

                    updated_offerings += 1
                    if apply:
                        db.add(offering)
                        db.commit()
                        db.refresh(offering)
                else:
                    desired_section = _choose_non_conflicting_section_id(
                        db=db,
                        course_id=int(course.course_id),
                        academic_year=int(target_year),
                        semester=int(r.semester),
                        preferred_section_id="A",
                        department_code=str(department_code),
                    )
                    offering = models.CourseOffering(
                        course_id=int(course.course_id),
                        professor_id=None,
                        is_professor_locked=False,
                        locked_lecture_room_id=None,
                        locked_lecture_timeslot_id=None,
                        locked_lab_room_id=None,
                        locked_lab_timeslot_id=None,
                        lecture_pattern=None,
                        lab_pattern=None,
                        department_id=str(dept_id),
                        curriculum_note=None,
                        academic_year=int(target_year),
                        semester=int(r.semester),
                        section_id=str(desired_section),
                        expected_student_count=None,
                        notes=None,
                    )
                    created_offerings += 1
                    if apply:
                        db.add(offering)
                        db.commit()
                        db.refresh(offering)

            # Assign professor if possible
            prof_id = _find_professor_id(db, teacher_raw=r.teacher_raw, department_id=str(dept_id))
            if prof_id is not None:
                if offering.professor_id is None or overwrite_professors:
                    offering.professor_id = int(prof_id)
                    offering.is_professor_locked = True
                    assigned_professors += 1
                    if apply:
                        db.add(offering)
                        db.commit()
                        db.refresh(offering)
                else:
                    skipped_professors += 1

        # Optionally delete offerings that do not exist in the curriculum CSV for the target term.
        # This is the "make offerings match courses" behavior.
        if delete_offerings_not_in_curriculum:
            if not curriculum_codes_by_term:
                print("WARN: delete_offerings_not_in_curriculum requested but curriculum had no (year,semester) rows; skipping deletions.")
            else:
                for (yr, sem), allowed_codes in sorted(curriculum_codes_by_term.items()):
                    if not allowed_codes:
                        continue
                    # Join to Course so we can match by course_code.
                    term_offs = (
                        db.query(models.CourseOffering, models.Course.course_code)
                        .join(models.Course, models.Course.course_id == models.CourseOffering.course_id)
                        .filter(models.CourseOffering.department_id == str(dept_id))
                        .filter(models.CourseOffering.academic_year == int(yr))
                        .filter(models.CourseOffering.semester == int(sem))
                        .all()
                    )

                    extras: list[models.CourseOffering] = []
                    for off, course_code in term_offs:
                        ccode = _norm_spaces(str(course_code or "")).upper()
                        if ccode and ccode not in allowed_codes:
                            extras.append(off)

                    if extras:
                        print(f"Extra offerings not in curriculum for AY{yr} S{sem}: {len(extras)}")
                        for off in extras[:25]:
                            try:
                                cc = str(off.course.course_code) if off.course else "(missing course)"
                            except Exception:
                                cc = "(unknown)"
                            print(f"- offering_id={off.offering_id} course={cc} section={off.section_id}")

                        deleted_offerings += len(extras)
                        if apply:
                            for off in extras:
                                db.delete(off)
                            db.commit()

        if missing_courses:
            uniq = sorted(set(missing_courses))
            print(f"Missing courses referenced by curriculum: {len(uniq)} (first 20 shown)")
            for code in uniq[:20]:
                print(f"- {code}")

        print("=")
        print(f"course_departments created: {created_cd}")
        print(f"offerings created: {created_offerings}")
        print(f"offerings updated (semester move): {updated_offerings}")
        print(f"offerings deleted (not in curriculum): {deleted_offerings}")
        print(f"professors assigned: {assigned_professors} (skipped existing: {skipped_professors})")

        if not apply:
            print("DRY RUN: no changes were applied (use --apply to commit).")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Fix offerings to match a curriculum CSV")
    parser.add_argument("--department-code", required=True, help="Department code/id (e.g., CPE, ECE)")
    parser.add_argument("--curriculum-file", required=True, help="Path to curriculum CSV")
    parser.add_argument("--academic-year", type=int, default=None, help="Override academic year for created/updated offerings")
    parser.add_argument("--overwrite-professors", action="store_true", help="Overwrite existing professor assignments")
    parser.add_argument("--create-missing-courses", action="store_true", help="Create missing courses referenced by curriculum")
    parser.add_argument(
        "--delete-offerings-not-in-curriculum",
        action="store_true",
        help="Delete CourseOfferings for the target term+dept whose course_code is not present in the curriculum CSV (dangerous; use --dry-run first)",
    )

    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="Commit changes")
    mode.add_argument("--dry-run", action="store_true", help="Preview changes (default)")

    args = parser.parse_args()

    apply = bool(args.apply)
    if not args.apply and not args.dry_run:
        apply = False

    return fix_curriculum_offerings(
        department_code=str(args.department_code),
        curriculum_file=str(args.curriculum_file),
        academic_year=(int(args.academic_year) if args.academic_year is not None else None),
        overwrite_professors=bool(args.overwrite_professors),
        create_missing_courses=bool(args.create_missing_courses),
        delete_offerings_not_in_curriculum=bool(args.delete_offerings_not_in_curriculum),
        apply=apply,
    )


if __name__ == "__main__":
    raise SystemExit(main())
