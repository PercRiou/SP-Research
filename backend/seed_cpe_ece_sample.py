"""\
Seed a realistic sample dataset for the ECE + CPE departments using CSV inputs.

By default, this script reads from the repo folder `cpe_ece_department/`:
- Rooms: `ECE-CPE Department - Rooms _ Custodians.csv` (fallback: `room.csv`)
- Curricula:
    - `new ece curriculum.csv`
    - `old ece curriculum.csv`
    - `new cpe curriculum.csv`
    - `old cpe curriculum.csv`

It will:
- Create departments: ECE, CPE
- Ensure timeslots exist
- Import rooms and link them to both departments
- Import courses + professors from the curriculum CSVs
- Create course_offerings for AY 2025 (Sem 1 & 2) using the rollout mapping:
    - ECE: Year 1–2 -> NEW, Year 3–4 -> OLD
    - CPE: Year 1 -> NEW, Year 2–4 -> OLD

Run
- Local: `python backend/seed_cpe_ece_sample.py`
- Docker: `docker compose exec backend python seed_cpe_ece_sample.py`

Notes
- Offerings are NOT professor-locked (so the solver can move assignments).
- Summer rows in curricula are ignored (DB semester is integer).
"""

from __future__ import annotations

import csv
import re
import zlib
import argparse
from dataclasses import dataclass
from datetime import date, time
from pathlib import Path
from typing import Iterable, Optional

from sqlalchemy import func

from app.database import SessionLocal, engine
from app import models


# Ensure tables exist
models.Base.metadata.create_all(bind=engine)


def _purge_non_system_data(db) -> None:
    """Delete existing dataset so only CPE/ECE seed remains.

    Keeps `violation_rules` (system configuration).
    """

    # 1) Most-dependent tables first
    db.query(models.ScheduleViolation).delete(synchronize_session=False)
    db.query(models.GeneratedSchedule).delete(synchronize_session=False)
    db.query(models.UnmatchedSolverEntry).delete(synchronize_session=False)
    db.query(models.ManualScheduleUpload).delete(synchronize_session=False)
    db.query(models.SolverRun).delete(synchronize_session=False)

    # 2) Constraint tables
    db.query(models.CourseTimeslot).delete(synchronize_session=False)
    db.query(models.ProfessorTimeslot).delete(synchronize_session=False)

    # 3) Offerings and master data
    db.query(models.CourseOffering).delete(synchronize_session=False)
    db.query(models.CourseDepartment).delete(synchronize_session=False)
    db.query(models.Course).delete(synchronize_session=False)

    db.query(models.RoomDepartment).delete(synchronize_session=False)
    db.query(models.Room).delete(synchronize_session=False)
    db.query(models.Custodian).delete(synchronize_session=False)

    db.query(models.CurriculumVersion).delete(synchronize_session=False)
    db.query(models.Professor).delete(synchronize_session=False)
    db.query(models.Department).delete(synchronize_session=False)

    # 4) Timeslots are not strictly "system"; wipe to keep the DB clean & deterministic.
    db.query(models.Timeslot).delete(synchronize_session=False)

    db.flush()


def _upsert(db, model_cls, *, lookup: dict, values: dict):
    instance = db.query(model_cls).filter_by(**lookup).one_or_none()
    if instance is None:
        instance = model_cls(**{**lookup, **values})
        db.add(instance)
        db.flush()
        return instance, True

    for key, value in values.items():
        setattr(instance, key, value)
    db.flush()
    return instance, False


def _ensure_timeslots(db) -> None:
    # Target grid: 07:30 AM – 09:00 PM, Monday–Saturday.
    # Keep timeslots simple & consistent for the solver: contiguous 90-minute blocks.
    slot_starts = [
        time(7, 30),
        time(9, 0),
        time(10, 30),
        time(12, 0),
        time(13, 30),
        time(15, 0),
        time(16, 30),
        time(18, 0),
        time(19, 30),
    ]
    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
    timeslots_data: list[tuple[str, time, time, float]] = []

    for day in days:
        for start in slot_starts:
            end_hour = start.hour
            end_minute = start.minute + 90
            end_hour += end_minute // 60
            end_minute = end_minute % 60
            end = time(end_hour, end_minute)
            timeslots_data.append((day, start, end, 1.5))

    for day, start, end, duration in timeslots_data:
        existing = (
            db.query(models.Timeslot)
            .filter_by(day_of_week=day, start_time=start, end_time=end)
            .one_or_none()
        )
        if existing is None:
            db.add(
                models.Timeslot(
                    day_of_week=day,
                    start_time=start,
                    end_time=end,
                    duration_hours=duration,
                    is_blocked=False,
                )
            )
        else:
            # Keep user-managed fields (e.g., is_blocked/notes) intact.
            if existing.duration_hours != duration:
                existing.duration_hours = duration


def _canonical_room_code(raw_name: str) -> str:
    # Prefer the first segment before '/' as the code; then normalize.
    code = (raw_name.split("/")[0] if raw_name else "").strip().upper()
    code = code.replace(" ", "_")
    code = re.sub(r"[^A-Z0-9_]+", "", code)
    code = code[:20] if len(code) > 20 else code
    return code or "ROOM"


def _unique_code(existing: set[str], base: str, *, max_len: int = 20) -> str:
    if base not in existing:
        existing.add(base)
        return base

    i = 2
    while True:
        suffix = f"_{i}"
        candidate = (base[: max_len - len(suffix)] + suffix) if len(base) + len(suffix) > max_len else base + suffix
        if candidate not in existing:
            existing.add(candidate)
            return candidate
        i += 1


def _repo_root() -> Path:
    # backend/seed_cpe_ece_sample.py -> repo root
    return Path(__file__).resolve().parents[1]


def _boolish(value: object) -> bool:
    return str(value or "").strip().lower() in {"yes", "y", "true", "1"}


def _parse_int(value: object) -> Optional[int]:
    s = str(value or "").strip()
    if not s:
        return None
    try:
        return int(float(s))
    except ValueError:
        return None


def _parse_year_level(value: object) -> Optional[int]:
    s = str(value or "").strip()
    if not s:
        return None
    # Accept "1", "1st Year", "2nd Year", etc.
    m = re.search(r"(\d+)", s)
    if not m:
        return None
    try:
        return int(m.group(1))
    except ValueError:
        return None


def _parse_semester(value: object) -> Optional[int]:
    s = str(value or "").strip().lower()
    if not s:
        return None
    if s in {"1", "1st", "first", "sem1", "semester 1"}:
        return 1
    if s in {"2", "2nd", "second", "sem2", "semester 2"}:
        return 2
    # Old ECE CSV includes "Summer"; DB semester is int -> skip.
    return _parse_int(s)


def _clean_person_name(value: object) -> str:
    name = str(value or "").strip()
    if not name or name in {"-", "(missing)", "missing"}:
        return ""
    name = re.sub(r"\s+", " ", name)
    return name


def _split_multi(value: object) -> list[str]:
    s = str(value or "").strip()
    if not s or s in {"-", "(missing)", "missing"}:
        return []
    s = s.replace(" ", " ")
    # Common separators seen in CSV: " / ", "/", ";", ","
    parts = re.split(r"\s*/\s*|\s*;\s*|\s*,\s*", s)
    return [p.strip() for p in parts if p.strip() and p.strip() not in {"-", "(missing)", "missing"}]


def _employee_id_for(dept_id: str, display_name: str) -> str:
    # employee_id is VARCHAR(20). Use stable, short hash to avoid collisions.
    digest = zlib.adler32(display_name.encode("utf-8")) & 0xFFFFFFFF
    return f"{dept_id}{digest:08d}"[:20]


def _normalize_course_code(
    raw_code: str,
    *,
    dept_id: str,
    course_name: str,
    year_level: int,
    semester: Optional[int],
) -> str:
    """Return a DB-safe, deterministic course_code.

    The CSVs occasionally contain placeholders like "Track A/B" for professional electives.
    Since `courses.course_code` is UNIQUE, we must map those placeholders to stable codes
    (otherwise all electives collapse into a single Course record).
    """

    code_raw = str(raw_code or "").strip()
    name_raw = str(course_name or "").strip()

    if "track" in code_raw.lower():
        # Prefer a readable deterministic code for electives.
        # Example: CPEPE1Y3S1
        num = ""
        m = re.search(r"(\d+)", name_raw)
        if m:
            num = m.group(1)
        sem = semester if semester in (1, 2) else 0
        base = f"{dept_id}PE{num or 'X'}Y{int(year_level)}S{int(sem)}"
        base = re.sub(r"[^A-Za-z0-9]+", "", base).upper()
        return base[:20] if len(base) > 20 else base

    # Normal codes: uppercase, remove whitespace and unsafe chars.
    code = re.sub(r"\s+", "", code_raw).upper()
    code = re.sub(r"[^A-Z0-9_]+", "", code)
    return (code[:20] if len(code) > 20 else code) or "COURSE"


@dataclass(frozen=True)
class CurriculumRow:
    dept_id: str
    tag: str  # "old" or "new" (from filename mapping)
    course_code: str
    course_name: str
    year_level: int
    semester: Optional[int]
    version_year: Optional[int]
    is_lab: bool
    units: int
    lecture_units: int
    lab_units: int
    professor_name: str


def _load_curriculum_rows(csv_path: Path, *, dept_id: str, tag: str) -> list[CurriculumRow]:
    rows: list[CurriculumRow] = []
    with csv_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        for raw in reader:
            # Normalize keys by direct access; support both file formats.
            course_code_raw = (
                raw.get("course_code")
                or raw.get("Course Code")
                or raw.get("Course Code ")
                or raw.get("Course code")
                or raw.get("CourseCode")
                or ""
            ).strip()
            if not course_code_raw or course_code_raw in {"-", "(missing)", "missing"}:
                continue

            course_name = (
                raw.get("course_name")
                or raw.get("Course Name")
                or raw.get("Course Title")
                or raw.get("Course")
                or raw.get("Course Name ")
                or ""
            ).strip()
            if not course_name:
                continue

            year_level = _parse_year_level(raw.get("year_level") or raw.get("Year Level"))
            if year_level is None:
                continue

            semester = _parse_semester(raw.get("semester") or raw.get("Semester") or raw.get("Sem"))

            course_code = _normalize_course_code(
                course_code_raw,
                dept_id=dept_id,
                course_name=course_name,
                year_level=int(year_level),
                semester=semester,
            )

            version_year = _parse_int(
                raw.get("curriculum_year")
                or raw.get("Curriculum version")
                or raw.get("Curriculum Version")
                or raw.get("Curriculum")
                or raw.get("Curriculum year")
            )

            is_lab = _boolish(raw.get("is_lab") or raw.get("lab") or raw.get("Lab") or raw.get("Lab?") or raw.get("Lab ?"))

            units = _parse_int(raw.get("units") or raw.get("Credit Unit") or raw.get("Credit Units") or raw.get("Units") or raw.get("Unit"))
            units = units if units is not None else 3

            lec_u = _parse_int(
                raw.get("lecture_units")
                or raw.get("Credit Units Lec")
                or raw.get("Credit Unit Lec")
                or raw.get("Pay units lec")
                or raw.get("Pay Units Lec")
            )
            lab_u = _parse_int(
                raw.get("lab_units")
                or raw.get("Credit Units Lab")
                or raw.get("Credit Unit Lab")
                or raw.get("pay units lab")
                or raw.get("Pay Units Lab")
            )

            if lec_u is None and lab_u is None:
                # Fall back to a simple inference.
                lec_u = 0 if is_lab else units
                lab_u = units if is_lab else 0
            else:
                lec_u = lec_u or 0
                lab_u = lab_u or 0

            # Prefer the explicit professor column when present; fall back to "Teacher Name".
            prof = _clean_person_name(raw.get("professor_name") or raw.get("Professor Name"))
            if not prof:
                prof = _clean_person_name(raw.get("Teacher Name"))
            # Some rows contain multiple teachers like "LABRADOR / PAJE".
            if prof:
                prof = _split_multi(prof)[0] if len(_split_multi(prof)) > 0 else prof

            rows.append(
                CurriculumRow(
                    dept_id=dept_id,
                    tag=tag,
                    course_code=course_code,
                    course_name=course_name,
                    year_level=int(year_level),
                    semester=semester if semester in (1, 2) else None,
                    version_year=version_year,
                    is_lab=bool(is_lab),
                    units=int(units),
                    lecture_units=int(lec_u),
                    lab_units=int(lab_u),
                    professor_name=prof,
                )
            )
    return rows


def seed_cpe_ece_sample(*, purge: bool = False) -> None:
    repo_root = _repo_root()
    default_root_dir = repo_root / "cpe_ece_department"
    bundled_dir = Path(__file__).resolve().parent / "seed_data" / "cpe_ece_department"

    env_dir = __import__("os").environ.get("CPE_ECE_DATA_DIR")
    if env_dir:
        data_dir = Path(env_dir).resolve()
    else:
        # Local dev: repo-root folder. Docker: fall back to bundled seed_data.
        data_dir = default_root_dir if default_root_dir.exists() else bundled_dir

    if not data_dir.exists():
        raise FileNotFoundError(
            f"Missing data directory: {data_dir} (set CPE_ECE_DATA_DIR to override)"
        )

    rooms_csv = data_dir / "ECE-CPE Department - Rooms _ Custodians.csv"
    if not rooms_csv.exists():
        rooms_csv = data_dir / "room.csv"
    if not rooms_csv.exists():
        raise FileNotFoundError(
            "Missing rooms CSV. Expected either 'ECE-CPE Department - Rooms _ Custodians.csv' or 'room.csv' in: "
            + str(data_dir)
        )

    curriculum_files = {
        ("ECE", "new"): data_dir / "new ece curriculum.csv",
        ("ECE", "old"): data_dir / "old ece curriculum.csv",
        ("CPE", "new"): data_dir / "new cpe curriculum.csv",
        ("CPE", "old"): data_dir / "old cpe curriculum.csv",
    }
    missing = [str(p) for p in curriculum_files.values() if not p.exists()]
    if missing:
        raise FileNotFoundError("Missing curriculum CSV files: " + ", ".join(missing))

    db = SessionLocal()
    try:
        print("Seeding ECE/CPE sample dataset...")

        if purge:
            print("PURGE enabled: deleting existing non-system data...")
            _purge_non_system_data(db)
            db.commit()
            print("Purge complete.")

        # Departments
        dept_ece, _ = _upsert(
            db,
            models.Department,
            lookup={"department_id": "ECE"},
            values={
                "department_code": "ECE",
                "department_name": "Electrical and Electronics Engineering",
                "description": "ECE sample department (seeded)",
            },
        )
        dept_cpe, _ = _upsert(
            db,
            models.Department,
            lookup={"department_id": "CPE"},
            values={
                "department_code": "CPE",
                "department_name": "Computer Engineering",
                "description": "CPE sample department (seeded)",
            },
        )

        # Timeslots (needed for scheduling)
        _ensure_timeslots(db)

        # Custodians (simple defaults)
        cust_ece, _ = _upsert(
            db,
            models.Custodian,
            lookup={"employee_id": "ECECUST001"},
            values={
                "first_name": "ECE",
                "last_name": "Custodian",
                "email": "ece.custodian@example.edu",
                "department_id": dept_ece.department_id,
                "work_start_time": time(7, 0),
                "work_end_time": time(17, 0),
                "max_daily_hours": 10.0,
            },
        )
        cust_cpe, _ = _upsert(
            db,
            models.Custodian,
            lookup={"employee_id": "CPECUST001"},
            values={
                "first_name": "CPE",
                "last_name": "Custodian",
                "email": "cpe.custodian@example.edu",
                "department_id": dept_cpe.department_id,
                "work_start_time": time(8, 0),
                "work_end_time": time(18, 0),
                "max_daily_hours": 10.0,
            },
        )

        # Import rooms from CSV (idempotent: upsert by room_name)
        existing_codes = {r.room_code for r in db.query(models.Room.room_code).all()}
        created_rooms = 0
        imported_room_names: list[str] = []
        with rooms_csv.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                raw_name = (row.get("room_name") or row.get("Room Name") or "").strip()
                if not raw_name:
                    continue

                imported_room_names.append(raw_name)

                is_lab = _boolish(row.get("is_lab") or row.get("Lab?") or row.get("Lab") or row.get("Lab? "))

                existing_by_name = (
                    db.query(models.Room)
                    .filter(models.Room.room_name == raw_name)
                    .order_by(models.Room.room_id.asc())
                    .first()
                )
                if existing_by_name is not None:
                    room_code = existing_by_name.room_code
                else:
                    base_code = _canonical_room_code(raw_name)
                    room_code = _unique_code(existing_codes, base_code)

                # Capacity is optional; default based on lab vs lecture room.
                capacity = _parse_int(row.get("capacity"))
                capacity = int(capacity) if capacity is not None else (40 if is_lab else 60)

                custodian_id = cust_ece.custodian_id if is_lab else None

                _, was_created = _upsert(
                    db,
                    models.Room,
                    lookup={"room_code": room_code},
                    values={
                        "room_name": raw_name,
                        "capacity": capacity,
                        "is_lab": bool(is_lab),
                        "custodian_id": custodian_id,
                    },
                )
                if was_created:
                    created_rooms += 1

        db.flush()

        # Cleanup: if older runs created duplicates (same room_name with different codes),
        # delete the extras only when they are safe to remove.
        # (Keeps the sample database tidy while avoiding FK breakage.)
        imported_set = set(imported_room_names)
        if imported_set:
            dup_names = (
                db.query(models.Room.room_name)
                .filter(models.Room.room_name.in_(imported_set))
                .group_by(models.Room.room_name)
                .having(func.count(models.Room.room_id) > 1)
                .all()
            )
            for (dup_name,) in dup_names:
                same = (
                    db.query(models.Room)
                    .filter(models.Room.room_name == dup_name)
                    .order_by(models.Room.room_id.asc())
                    .all()
                )
                if len(same) <= 1:
                    continue
                keep = same[0]
                for extra in same[1:]:
                    # If referenced by schedules or locked offerings, keep it.
                    has_sched = db.query(models.GeneratedSchedule).filter(models.GeneratedSchedule.room_id == extra.room_id).first()
                    has_lock = (
                        db.query(models.CourseOffering)
                        .filter(
                            (models.CourseOffering.locked_lecture_room_id == extra.room_id)
                            | (models.CourseOffering.locked_lab_room_id == extra.room_id)
                        )
                        .first()
                    )
                    if has_sched or has_lock:
                        continue
                    db.query(models.RoomDepartment).filter(models.RoomDepartment.room_id == extra.room_id).delete(synchronize_session=False)
                    db.delete(extra)
            db.flush()

        # Assign all imported rooms to both ECE and CPE (shared building inventory)
        rooms = db.query(models.Room).filter(models.Room.room_name.in_(set(imported_room_names))).all()

        for room in rooms:
            _upsert(
                db,
                models.RoomDepartment,
                lookup={"room_id": room.room_id, "department_id": dept_ece.department_id},
                values={"is_primary": True},
            )
            _upsert(
                db,
                models.RoomDepartment,
                lookup={"room_id": room.room_id, "department_id": dept_cpe.department_id},
                values={"is_primary": False},
            )

        # Load curricula from CSVs
        all_rows: list[CurriculumRow] = []
        for (dept_id, tag), path in curriculum_files.items():
            loaded = _load_curriculum_rows(path, dept_id=dept_id, tag=tag)
            all_rows.extend(loaded)

        # Curriculum versions (derive version_year from CSV values when possible; otherwise from filename tag)
        curriculum_ids: dict[tuple[str, str], int] = {}
        default_version_year: dict[tuple[str, str], int] = {
            ("ECE", "old"): 2018,
            ("ECE", "new"): 2024,
            ("CPE", "old"): 2018,
            ("CPE", "new"): 2024,
        }

        used_unique_keys: set[tuple[str, int, date]] = set()
        for dept_id in ("ECE", "CPE"):
            for tag in ("old", "new"):
                yrs = [r.version_year for r in all_rows if r.dept_id == dept_id and r.tag == tag and r.version_year]
                # If multiple years exist in the file, pick the most common; else fallback.
                version_year = int(max(set(yrs), key=yrs.count)) if yrs else int(default_version_year[(dept_id, tag)])
                active_from = date(int(version_year), 8, 1)

                # Guarantee uniqueness across (department_id, version_year, active_from) for old/new.
                # Some CSVs omit version columns, and both tags could otherwise collide.
                while (dept_id, int(version_year), active_from) in used_unique_keys:
                    # Keep within early August and deterministic.
                    next_day = active_from.day + 1
                    if next_day > 10:
                        raise RuntimeError(
                            f"Unable to create unique curriculum version for {dept_id} {tag} "
                            f"(version_year={version_year}) due to repeated collisions"
                        )
                    active_from = date(active_from.year, active_from.month, next_day)

                cv, _ = _upsert(
                    db,
                    models.CurriculumVersion,
                    lookup={"department_id": dept_id, "version_year": int(version_year), "active_from": active_from},
                    values={
                        "applicable_years": "1-4",
                        "active_until": None,
                        "description": f"{dept_id} curriculum ({tag}, {version_year}) imported from CSV",
                    },
                )
                used_unique_keys.add((dept_id, int(version_year), active_from))
                curriculum_ids[(dept_id, tag)] = cv.curriculum_version_id

        # Professors from CSV
        prof_by_key: dict[tuple[str, str], models.Professor] = {}
        for r in all_rows:
            if not r.professor_name:
                continue
            key = (r.dept_id, r.professor_name)
            if key in prof_by_key:
                continue

            # Parse "LAST, FIRST" format when possible.
            last = r.professor_name
            first = "Faculty"
            if "," in r.professor_name:
                parts = [p.strip() for p in r.professor_name.split(",", 1)]
                last = parts[0] or last
                first = parts[1] or first

            emp_id = _employee_id_for(r.dept_id, r.professor_name)
            prof, _ = _upsert(
                db,
                models.Professor,
                lookup={"employee_id": emp_id},
                values={
                    "first_name": first[:50],
                    "last_name": last[:50],
                    "department_id": r.dept_id,
                    "max_teaching_units": 27,
                    "min_teaching_units": 6,
                    "max_consecutive_classes": 3,
                    "notes": f"Imported from curriculum CSV as '{r.professor_name}'",
                },
            )
            prof_by_key[key] = prof

        # Courses + course_department links from CSV
        course_by_code: dict[str, models.Course] = {}
        for r in all_rows:
            course, _ = _upsert(
                db,
                models.Course,
                lookup={"course_code": r.course_code},
                values={
                    "course_name": r.course_name,
                    "year_level": int(r.year_level),
                    "is_lab": bool(r.is_lab or (r.lab_units and r.lab_units > 0)),
                    "units": int(r.units),
                    "lecture_hours": int(r.lecture_units),
                    "lab_hours": int(r.lab_units),
                    "description": "Imported from curriculum CSV",
                },
            )
            course_by_code[r.course_code] = course
            _upsert(
                db,
                models.CourseDepartment,
                lookup={"course_id": course.course_id, "department_id": r.dept_id},
                values={"is_primary": True},
            )

        # Offerings for AY 2025 Sem 1 & 2, based on real rollout mapping.
        def curriculum_tag_for_year_level(dept_id: str, year_level: int) -> str:
            if dept_id == "ECE":
                return "new" if year_level in (1, 2) else "old"
            if dept_id == "CPE":
                return "new" if year_level == 1 else "old"
            return "new" if year_level in (1, 2) else "old"

        def rows_for(dept_id: str, year_level: int, semester: int) -> list[CurriculumRow]:
            tag = curriculum_tag_for_year_level(dept_id, year_level)
            return [
                r
                for r in all_rows
                if r.dept_id == dept_id and r.tag == tag and r.year_level == year_level and r.semester == semester
            ]

        offering_count = 0
        for dept_id in ("ECE", "CPE"):
            for year_level in (1, 2, 3, 4):
                for semester in (1, 2):
                    cv_id = curriculum_ids[(dept_id, curriculum_tag_for_year_level(dept_id, year_level))]
                    section_id = f"{dept_id}{year_level}A"  # e.g., ECE1A, CPE3A
                    for r in rows_for(dept_id, year_level, semester):
                        course = course_by_code.get(r.course_code)
                        if course is None:
                            continue
                        prof = prof_by_key.get((dept_id, r.professor_name)) if r.professor_name else None

                        expected = 60 if year_level in (1, 2) else 45
                        _, created = _upsert(
                            db,
                            models.CourseOffering,
                            lookup={
                                "course_id": course.course_id,
                                "academic_year": 2025,
                                "semester": semester,
                                "section_id": section_id,
                            },
                            values={
                                "professor_id": prof.professor_id if prof else None,
                                "is_professor_locked": False,
                                "curriculum_version_id": cv_id,
                                "expected_student_count": expected,
                                "lecture_pattern": None,
                                "lab_pattern": None,
                            },
                        )
                        if created:
                            offering_count += 1

        db.commit()

        print(f"Rooms imported/updated from CSV: {len(set(imported_room_names))} (new: {created_rooms})")
        print("Created/updated departments: ECE, CPE")
        print("Created/updated curriculum versions from the curriculum CSVs")
        print(f"Created/updated courses from CSV: {len(course_by_code)}")
        print(f"Created/updated professors from CSV: {len(prof_by_key)}")
        print(f"Created/updated course_offerings for AY 2025: {offering_count}")
        print("Curriculum handling demo: ECE Y1-2 -> new, ECE Y3-4 -> old; CPE Y1 -> new, CPE Y2-4 -> old")

    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed CPE/ECE dataset from CSVs")
    parser.add_argument(
        "--purge",
        action="store_true",
        help="Delete existing dataset tables first (keeps violation_rules), then seed only CPE/ECE",
    )
    args = parser.parse_args()
    seed_cpe_ece_sample(purge=bool(args.purge))
