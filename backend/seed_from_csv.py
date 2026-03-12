"""Seed the database from the root `cpe_ece_department/*.csv` files.

This is intended to replace the old "final snapshot" seed.

What it seeds
- departments: CPE, ECE (upsert)
- timeslots: loaded from cleaned_timeslot_data_v2.csv when present, otherwise generated fallback set (upsert)
- violation_rules: via backend/ensure_violation_rules.py logic (upsert)
- professors: derived from CSV Professor Name (upsert)
- rooms + room_department: derived from CSV Room (upsert)
- courses + course_departments: derived from CSV course rows (upsert)
- course_offerings: created for `academic_year` and CSV semester (upsert)

The CSVs are treated as the source of truth for curriculum/course offerings.
"""

from __future__ import annotations

import csv
import io
import re
import hashlib
from dataclasses import dataclass
from datetime import time
from pathlib import Path
from typing import Iterable

from sqlalchemy.orm import Session

from sqlalchemy import delete

try:
    from tools.subject_mastery import (
        build_eligible_professors_by_course,
        load_subject_mastery_records,
        normalize_subject_code,
    )
except ImportError:
    from subject_mastery import (  # type: ignore
        build_eligible_professors_by_course,
        load_subject_mastery_records,
        normalize_subject_code,
    )


@dataclass(frozen=True)
class CsvRow:
    year_level: int
    course_code: str
    course_name: str
    curriculum_version: str | None
    semester: int
    is_lab: bool
    credit_units: int
    pay_units: int | None
    pay_units_lec: int | None
    pay_units_lab: int | None
    professor_name: str | None
    room_raw: str | None


def _derive_hours(row: CsvRow) -> tuple[int, int]:
    """Return (lecture_hours, lab_hours) for the course row.

    Policy (per request): Pay Units is the basis for total contact hours.
    - If Lab == No: all hours are lecture.
    - If Lab == Yes: use Pay Units Lec/Lab when present; otherwise infer a reasonable split.
    - Always keep lecture_hours + lab_hours == total_pay_units.
    """

    total = int(row.pay_units if row.pay_units is not None else row.credit_units)
    total = max(0, total)

    if not bool(row.is_lab):
        return total, 0

    lec = int(row.pay_units_lec or 0)
    lab = int(row.pay_units_lab or 0)

    # If split columns are missing/empty, infer.
    if lec == 0 and lab == 0:
        name_l = row.course_name.strip().lower()
        is_lab_only = ("laboratory" in name_l) or name_l.endswith(" lab") or name_l.endswith(" laboratory")
        if is_lab_only:
            return 0, total

        # Common convention: 6 contact-hours => 3 lecture + 3 lab.
        if total >= 6:
            lec = 3
            lab = total - lec
        else:
            # Small totals: default the remainder to lab.
            lec = max(0, total - 3)
            lab = total - lec

    # Enforce total hours.
    if (lec + lab) != total:
        # Keep lab part if present; fill the rest as lecture.
        if lab > 0:
            lec = max(0, total - lab)
        else:
            lec = total
        lab = max(0, total - lec)

    return int(lec), int(lab)


def _parse_bool(value: str | None) -> bool:
    if value is None:
        return False
    v = str(value).strip().lower()
    return v in {"yes", "y", "true", "1"}


def _parse_int(value: str | None) -> int | None:
    if value is None:
        return None
    v = str(value).strip()
    if not v:
        return None
    try:
        return int(float(v))
    except ValueError:
        return None


_YEAR_LEVEL_RE = re.compile(r"(\d+)")


def _parse_year_level(value: str | None) -> int:
    m = _YEAR_LEVEL_RE.search(str(value or ""))
    if not m:
        return 1
    try:
        return int(m.group(1))
    except ValueError:
        return 1


def _parse_semester(value: str | None) -> int:
    v = str(value or "").strip().lower()
    if v.startswith("1"):
        return 1
    if v.startswith("2"):
        return 2
    num = _parse_int(v)
    return int(num or 1)


# Known professor name aliases/abbreviations -> canonical form (lowercase keys)
_PROFESSOR_ALIASES: dict[str, str] = {
    "regond": "REGONDOLA",
}


def _clean_professor_name(value: str | None) -> str | None:
    """Clean and normalize professor name.

    Rules:
    - "unknown" or blank means unassigned (return None)
    - "name1 / name2" means either can teach; pick the first one
    - Known aliases (e.g., "regond" -> "regondola") are normalized
    - Single-word names like "CUETO" are treated as surnames
    """
    if value is None:
        return None
    v = re.sub(r"\s+", " ", str(value)).strip()
    if not v or v in {"-", "N/A", "n/a"}:
        return None

    # "Unknown" means unassigned - anyone can teach
    if v.lower() == "unknown":
        return None

    # Handle "name1 / name2" or "name1/name2" - pick the first professor
    # Do this BEFORE alias check since the full string might not match
    if "/" in v:
        parts = [p.strip() for p in v.split("/") if p.strip()]
        if parts:
            v = parts[0]

    # Check for known aliases (after splitting)
    v_lower = v.lower()
    if v_lower in _PROFESSOR_ALIASES:
        v = _PROFESSOR_ALIASES[v_lower]

    # Final check: if result is "unknown" after processing, treat as unassigned
    if v.lower() == "unknown":
        return None

    return v


def _clean_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _parse_clock_time(value: str | None) -> time:
    raw = str(value or "").strip()
    if not raw:
        raise ValueError("Missing clock time value")
    parts = raw.split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid clock time: {raw}")
    return time(int(parts[0]), int(parts[1]))


def _iter_cleaned_timeslot_rows(path: Path) -> Iterable[tuple[str, time, time, float, str | None]]:
    data = path.read_bytes()

    text_stream: io.StringIO | None = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text_stream = io.StringIO(data.decode(enc), newline="")
            break
        except UnicodeDecodeError:
            continue
    if text_stream is None:
        text_stream = io.StringIO(data.decode("latin-1", errors="replace"), newline="")

    reader = csv.DictReader(text_stream)
    for raw in reader:
        day = _clean_text(raw.get("Day"))
        if not day:
            continue
        start = _parse_clock_time(raw.get("Time Start"))
        end = _parse_clock_time(raw.get("Time End"))
        duration = float(str(raw.get("Duration") or "0").strip() or 0)
        notes = _clean_text(raw.get("Notes:")) or None
        yield day, start, end, duration, notes


def _iter_csv_rows(path: Path) -> Iterable[CsvRow]:
    data = path.read_bytes()

    # These CSVs are often exported from Excel on Windows; they may be cp1252.
    text_stream: io.StringIO | None = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text_stream = io.StringIO(data.decode(enc), newline="")
            break
        except UnicodeDecodeError:
            continue
    if text_stream is None:
        # Last resort: replace undecodable bytes.
        text_stream = io.StringIO(data.decode("latin-1", errors="replace"), newline="")

    reader = csv.DictReader(text_stream)
    for raw in reader:
        course_code = _clean_text(raw.get("Course Code")).strip()
        course_name = _clean_text(raw.get("Course Name")).strip()
        if not course_code or not course_name:
            continue

        yield CsvRow(
            year_level=_parse_year_level(raw.get("Year Level")),
            course_code=course_code,
            course_name=course_name,
            curriculum_version=_clean_text(raw.get("Curriculum Version")) or None,
            semester=_parse_semester(raw.get("Semester")),
            is_lab=_parse_bool(raw.get("Lab")),
            credit_units=int(_parse_int(raw.get("Credit Units")) or 0) or 1,
            pay_units=_parse_int(raw.get("Pay Units")),
            pay_units_lec=_parse_int(raw.get("Pay Units Lec")),
            pay_units_lab=_parse_int(raw.get("Pay Units Lab "))
            or _parse_int(raw.get("Pay Units Lab")),
            professor_name=_clean_professor_name(raw.get("Professor Name")),
            room_raw=_clean_text(raw.get("Room")) or None,
        )


def _split_rooms(room_raw: str | None) -> list[str]:
    if not room_raw:
        return []
    raw = str(room_raw).strip()
    if not raw or raw in {"-", "N/A", "n/a"}:
        return []

    # Normalize separators like " / " and "D317/COMMLAB"
    parts: list[str] = []
    for chunk in re.split(r"[/,]", raw):
        c = chunk.strip()
        if not c or c == "-":
            continue
        parts.append(c)

    # Handle cases like "CISCOLAB / D316" already covered, and "D414 / D316 / D418".
    # De-dup while preserving order.
    seen: set[str] = set()
    out: list[str] = []
    for p in parts:
        key = p.upper()
        if key in seen:
            continue
        seen.add(key)
        out.append(p)
    return out


def _append_note(existing: str | None, addition: str | None) -> str | None:
    extra = _clean_text(addition)
    if not extra:
        return existing
    current = _clean_text(existing)
    if not current:
        return extra
    if extra in current:
        return current
    return f"{current}; {extra}"


_NAME_TITLE_PREFIX_RE = re.compile(
    r"^\s*(ENGR\.?|DR\.?|PROF\.?|MR\.?|MS\.?|MRS\.?)\s+",
    flags=re.IGNORECASE,
)
_NAME_SUFFIX_RE = re.compile(r"\s+(JR\.?|SR\.?|II|III|IV)\s*$", flags=re.IGNORECASE)


def _strip_professor_titles(value: str) -> str:
    v = str(value or "").strip()
    # Remove repeated leading titles like "Engr. Dr.".
    while True:
        nv = _NAME_TITLE_PREFIX_RE.sub("", v)
        if nv == v:
            break
        v = nv.strip()
    # Remove suffixes like "Jr.".
    v = _NAME_SUFFIX_RE.sub("", v).strip()
    return v


def _normalize_employee_id(professor_name: str) -> str:
    """Generate a stable, department-independent employee_id.

    The CSVs do not provide real employee IDs; using a department-prefixed key creates
    duplicate professor rows when the same person appears in both CPE and ECE.

    We derive a canonical identity key from the professor's SURNAME ONLY, since:
    - The CSV data is inconsistent (sometimes "SOBREVILLA", sometimes "SOBREVILLA, Karla L.M.")
    - Same person should map to same record regardless of whether first name is included
    """

    cleaned = _strip_professor_titles(professor_name)
    first_name, last_name = _parse_professor_parts(cleaned)

    # Use ONLY the last name (surname) for identity key
    # This ensures "SOBREVILLA" and "SOBREVILLA, Karla L.M." map to the same person
    key = last_name.strip().upper()
    if not key or key == "UNKNOWN":
        # Fallback to full cleaned name if no surname
        key = re.sub(r"\s+", " ", cleaned).strip().upper() or "UNKNOWN"

    # 20 chars max in schema; keep it deterministic and collision-resistant.
    digest = hashlib.sha1(key.encode("utf-8")).hexdigest().upper()[:19]
    return f"P{digest}"


def _parse_professor_parts(professor_name: str) -> tuple[str, str]:
    name = professor_name.strip()
    if "," in name:
        last, first = name.split(",", 1)
        last = last.strip() or "Unknown"
        first = first.strip() or "Unknown"
        return first.title(), last.title()

    # Single token or space-separated; keep last token as last name.
    tokens = [t for t in re.split(r"\s+", name) if t]
    if not tokens:
        return "Unknown", "Unknown"
    if len(tokens) == 1:
        return "Unknown", tokens[0].title()
    return " ".join(tokens[:-1]).title(), tokens[-1].title()


def ensure_departments(db: Session) -> None:
    from app import models

    for d in [
        {
            "department_id": "CPE",
            "department_code": "CPE",
            "department_name": "Computer Engineering",
            "description": "Seeded from CSV",
        },
        {
            "department_id": "ECE",
            "department_code": "ECE",
            "department_name": "Electrical and Electronics Engineering",
            "description": "Seeded from CSV",
        },
    ]:
        existing = db.query(models.Department).filter_by(department_id=d["department_id"]).one_or_none()
        if existing is None:
            db.add(models.Department(**d))
        else:
            existing.department_code = d["department_code"]
            existing.department_name = d["department_name"]
            existing.description = d["description"]

    db.flush()


def ensure_timeslots(db: Session, csv_dir: Path) -> None:
    """Ensure the DB contains the cleaned timeslot grid.

    When cleaned_timeslot_data_v2.csv is present, it is the source of truth.
    Otherwise fall back to the older deterministic generator.
    """

    from app import models

    cleaned_csv = csv_dir / "cleaned_timeslot_data_v2.csv"

    def add_slot(day: str, start: time, end: time, *, duration_hours: float | None = None, notes: str | None = None) -> None:
        existing = (
            db.query(models.Timeslot)
            .filter_by(day_of_week=day, start_time=start, end_time=end)
            .one_or_none()
        )
        if duration_hours is None:
            seconds = (
                (end.hour * 3600 + end.minute * 60 + end.second)
                - (start.hour * 3600 + start.minute * 60 + start.second)
            )
            duration_hours = round(seconds / 3600.0, 2)

        if existing is None:
            db.add(
                models.Timeslot(
                    day_of_week=day,
                    start_time=start,
                    end_time=end,
                    duration_hours=duration_hours,
                    is_blocked=False,
                    notes=notes,
                )
            )
        else:
            existing.duration_hours = duration_hours
            existing.is_blocked = False
            existing.notes = notes

    if cleaned_csv.exists():
        for day, start, end, duration_hours, notes in _iter_cleaned_timeslot_rows(cleaned_csv):
            add_slot(day, start, end, duration_hours=duration_hours, notes=notes)
        db.flush()
        return

    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]

    # Standard start times.
    start_times = [
        time(7, 30),
        time(9, 0),
        time(10, 30),
        time(12, 0),
        time(13, 30),
        time(15, 0),
        time(16, 30),
        time(18, 0),
    ]

    # Common durations in hours.
    durations = [1.0, 1.5, 2.0]

    # Lab blocks (3 hours) often start at 08:00 or 13:30.
    lab_starts = [time(8, 0), time(13, 30)]

    for day in days:
        for st in start_times:
            for d in durations:
                minutes = int(d * 60)
                end_minutes = st.hour * 60 + st.minute + minutes
                if end_minutes > 20 * 60:
                    continue
                end = time(end_minutes // 60, end_minutes % 60)
                add_slot(day, st, end, notes=None)

        for st in lab_starts:
            end_minutes = st.hour * 60 + st.minute + 180
            if end_minutes <= 20 * 60:
                end = time(end_minutes // 60, end_minutes % 60)
                add_slot(day, st, end, notes=None)

    db.flush()


def ensure_violation_rules(db: Session) -> None:
    # Reuse the canonical rule definitions.
    from ensure_violation_rules import REQUIRED_RULES
    from app import models

    for rule_data in REQUIRED_RULES:
        existing = (
            db.query(models.ViolationRule)
            .filter(models.ViolationRule.rule_code == rule_data["rule_code"])
            .first()
        )
        if existing:
            existing.rule_name = rule_data["rule_name"]
            existing.constraint_type = rule_data["constraint_type"]
            existing.enabled = True
            existing.penalty_points = rule_data.get("penalty_points")
            existing.description = rule_data.get("description")
        else:
            db.add(models.ViolationRule(**rule_data))

    db.flush()


def seed_from_csv(
    *,
    db: Session,
    csv_dir: Path,
    academic_year: int,
    section_id: str,
    prof_data_csv: Path | None = None,
) -> None:
    from app import models

    ensure_departments(db)
    ensure_timeslots(db, csv_dir)
    ensure_violation_rules(db)

    mastery_records = []
    resolved_prof_data_csv = prof_data_csv if prof_data_csv is not None else (csv_dir / "Prof Data.csv")
    if resolved_prof_data_csv.exists():
        mastery_records = load_subject_mastery_records(resolved_prof_data_csv)

    dept_files = [
        ("CPE", csv_dir / "CPE DATA.csv"),
        ("ECE", csv_dir / "ECE DATA.csv"),
    ]

    # Cache maps
    rooms_by_code: dict[str, models.Room] = {r.room_code.upper(): r for r in db.query(models.Room).all()}
    professors_by_emp: dict[str, models.Professor] = {p.employee_id: p for p in db.query(models.Professor).all()}

    def ensure_room_department_link(room_id: int, dept_id: str) -> None:
        existing_rd = (
            db.query(models.RoomDepartment)
            .filter_by(room_id=room_id, department_id=dept_id)
            .one_or_none()
        )
        if existing_rd is not None:
            return

        # Allow rooms to be shared across departments. Mark only one department as primary.
        has_any_link = (
            db.query(models.RoomDepartment)
            .filter_by(room_id=room_id)
            .first()
            is not None
        )
        db.add(models.RoomDepartment(room_id=room_id, department_id=dept_id, is_primary=(not has_any_link)))
        db.flush()

    def get_or_create_room(dept_id: str, room_code: str, *, is_lab_hint: bool) -> models.Room:
        code_key = room_code.upper()
        existing = rooms_by_code.get(code_key)
        if existing is not None:
            # Rooms can appear first in lecture rows then later in lab rows.
            # Upgrade to lab when we ever see it used for a lab.
            want_lab = bool(is_lab_hint or ("LAB" in code_key))
            if want_lab and not bool(getattr(existing, "is_lab", False)):
                existing.is_lab = True
                db.flush()

            # Ensure department link exists (rooms can be shared across departments).
            ensure_room_department_link(int(existing.room_id), dept_id)
            return existing

        # Minimal, portable room record (capacity not provided by these CSVs).
        is_lab = bool(is_lab_hint or ("LAB" in code_key))
        room = models.Room(
            room_code=room_code,
            room_name=room_code,
            capacity=40,
            is_lab=is_lab,
            custodian_id=None,
            notes="Seeded from CSV",
        )
        db.add(room)
        db.flush()
        rooms_by_code[code_key] = room

        # Link room to department (rooms can be shared across departments).
        ensure_room_department_link(int(room.room_id), dept_id)

        return room

    def get_or_create_professor(dept_id: str, professor_name: str) -> models.Professor:
        emp = _normalize_employee_id(professor_name)
        existing = professors_by_emp.get(emp)
        if existing is not None:
            # If the same professor appears in both CPE and ECE datasets, keep a single
            # professor record. Prefer ECE as the owning department when there's a conflict.
            if str(getattr(existing, "department_id", "") or "") != dept_id and dept_id == "ECE":
                existing.department_id = dept_id

            # Update first name if we now have a more complete name
            # (e.g., existing has "Unknown" but new row has "Karla L.M.")
            cleaned_name = _strip_professor_titles(professor_name)
            first_name, last_name = _parse_professor_parts(cleaned_name)
            existing_first = str(getattr(existing, "first_name", "") or "").strip()
            if existing_first.lower() == "unknown" and first_name.lower() != "unknown":
                existing.first_name = first_name
                db.flush()

            return existing

        cleaned_name = _strip_professor_titles(professor_name)
        first_name, last_name = _parse_professor_parts(cleaned_name)
        prof = models.Professor(
            employee_id=emp,
            first_name=first_name,
            last_name=last_name,
            department_id=dept_id,
            max_teaching_units=15,
            min_teaching_units=8,
            max_consecutive_classes=3,
            notes="Seeded from CSV",
        )
        db.add(prof)
        db.flush()
        professors_by_emp[emp] = prof
        return prof

    def find_course_for_dept(dept_id: str, course_code: str, course_name: str) -> models.Course | None:
        return (
            db.query(models.Course)
            .join(models.CourseDepartment, models.Course.course_id == models.CourseDepartment.course_id)
            .filter(models.CourseDepartment.department_id == dept_id)
            .filter(models.Course.course_code == course_code)
            .filter(models.Course.course_name == course_name)
            .one_or_none()
        )

    for dept_id, csv_path in dept_files:
        if not csv_path.exists():
            raise FileNotFoundError(str(csv_path))

        for row in _iter_csv_rows(csv_path):
            # Upsert course for this department
            course = find_course_for_dept(dept_id, row.course_code, row.course_name)
            if course is None:
                pay_units = row.pay_units if row.pay_units is not None else row.credit_units
                lec_hours, lab_hours = _derive_hours(row)

                course = models.Course(
                    course_code=row.course_code,
                    course_name=row.course_name,
                    year_level=row.year_level,
                    is_lab=bool(lab_hours > 0),
                    units=row.credit_units,
                    pay_units=pay_units,
                    lecture_hours=int(lec_hours),
                    lab_hours=int(lab_hours),
                    description=None,
                )
                db.add(course)
                db.flush()

                db.add(models.CourseDepartment(course_id=course.course_id, department_id=dept_id, is_primary=True))
                db.flush()
            else:
                course.course_name = row.course_name
                course.year_level = row.year_level
                course.units = row.credit_units
                course.pay_units = row.pay_units if row.pay_units is not None else row.credit_units

                lec_hours, lab_hours = _derive_hours(row)
                course.lecture_hours = int(lec_hours)
                course.lab_hours = int(lab_hours)
                course.is_lab = bool(int(lab_hours) > 0)
                db.flush()

            # Rooms
            room_codes = _split_rooms(row.room_raw)
            locked_room = None
            if room_codes:
                locked_room = get_or_create_room(dept_id, room_codes[0], is_lab_hint=row.is_lab)

            # Professor
            professor = None
            if row.professor_name:
                professor = get_or_create_professor(dept_id, row.professor_name)

            # Offering for the target academic year
            offering = (
                db.query(models.CourseOffering)
                .filter_by(
                    course_id=course.course_id,
                    academic_year=academic_year,
                    semester=row.semester,
                    section_id=section_id,
                )
                .one_or_none()
            )

            curriculum_note = (
                f"curriculum_version={row.curriculum_version}" if row.curriculum_version else None
            )

            if offering is None:
                offering = models.CourseOffering(
                    course_id=course.course_id,
                    professor_id=professor.professor_id if professor else None,
                    is_professor_locked=bool(professor),
                    locked_lecture_room_id=None,
                    locked_lecture_timeslot_id=None,
                    locked_lab_room_id=None,
                    locked_lab_timeslot_id=None,
                    lecture_pattern=None,
                    lab_pattern=None,
                    department_id=dept_id,
                    curriculum_note=curriculum_note,
                    academic_year=academic_year,
                    semester=row.semester,
                    section_id=section_id,
                    expected_student_count=None,
                    notes="Seeded from CSV",
                )
                if locked_room is not None:
                    # Only laboratory courses should carry a locked room from the CSV.
                    # For lecture-only courses, keep rooms unlocked to preserve feasibility.
                    if row.is_lab:
                        offering.locked_lab_room_id = locked_room.room_id
                db.add(offering)
            else:
                offering.department_id = dept_id
                offering.professor_id = professor.professor_id if professor else None
                offering.is_professor_locked = bool(professor)
                offering.curriculum_note = curriculum_note
                if locked_room is not None:
                    if row.is_lab:
                        offering.locked_lab_room_id = locked_room.room_id
                    else:
                        # Clear any previously seeded lecture lock for non-lab courses.
                        offering.locked_lecture_room_id = None

                # Even if no room is present in the CSV row, ensure we don't keep stale
                # lecture locks for lecture-only courses.
                if not row.is_lab:
                    offering.locked_lecture_room_id = None

            db.flush()

    if mastery_records:
        professor_catalog = list(db.query(models.Professor).all())
        eligible_professors_by_course = build_eligible_professors_by_course(
            (
                (professor.employee_id, professor.first_name, professor.last_name)
                for professor in professor_catalog
            ),
            mastery_records,
        )
        professors_by_id = {int(professor.professor_id): professor for professor in professor_catalog if professor.professor_id is not None}
        courses_by_id = {int(course.course_id): course for course in db.query(models.Course).all() if course.course_id is not None}

        seeded_offerings = (
            db.query(models.CourseOffering)
            .filter(models.CourseOffering.academic_year == int(academic_year))
            .filter(models.CourseOffering.section_id == str(section_id))
            .all()
        )

        for offering in seeded_offerings:
            course = courses_by_id.get(int(offering.course_id))
            if course is None:
                continue

            eligible_employee_ids = list(
                eligible_professors_by_course.get(
                    (int(offering.semester), normalize_subject_code(course.course_code)),
                    [],
                )
            )
            eligible_professor_ids = [
                int(professors_by_emp[employee_id].professor_id)
                for employee_id in eligible_employee_ids
                if employee_id in professors_by_emp and professors_by_emp[employee_id].professor_id is not None
            ]

            if offering.professor_id is not None and int(offering.professor_id) not in eligible_professor_ids:
                eligible_professor_ids.append(int(offering.professor_id))
                eligible_professor_ids.sort()
                assigned_professor = professors_by_id.get(int(offering.professor_id))
                offering.notes = _append_note(
                    offering.notes,
                    (
                        f"Assigned professor {assigned_professor.employee_id if assigned_professor else int(offering.professor_id)} "
                        f"is not listed in Prof Data.csv subject mastery for {course.course_code} semester {int(offering.semester)}"
                    ),
                )

            db.execute(
                delete(models.CourseOfferingProfessor).where(
                    models.CourseOfferingProfessor.offering_id == int(offering.offering_id)
                )
            )
            for professor_id in sorted(set(eligible_professor_ids)):
                db.add(
                    models.CourseOfferingProfessor(
                        offering_id=int(offering.offering_id),
                        professor_id=int(professor_id),
                    )
                )

        db.flush()
