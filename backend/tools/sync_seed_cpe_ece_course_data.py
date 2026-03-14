"""Sync course-derived seed data from department CSV files.

This updates only the seed sections that are directly driven by department
CSVs:
- courses
- course_departments
- course_rooms
- course_timeslots (remove stale references for replaced course codes)
- course_offerings
- course_offering_professors

It intentionally preserves existing professors, rooms, departments, timeslots,
and all non-target-department course data. Professor assignments are matched
against the existing seed professor catalog by name; unresolved placeholder
names remain unlocked and are recorded in offering notes.

Run from the repo root:
  python backend/tools/sync_seed_cpe_ece_course_data.py
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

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


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SEED_PATH = REPO_ROOT / "backend" / "seed_data" / "final_seed_snapshot.json"
DEFAULT_CPE_CSV = REPO_ROOT / "cpe_ece_department" / "CPE dept.csv"
DEFAULT_ECE_CSV = REPO_ROOT / "cpe_ece_department" / "ECE dept.csv"
DEFAULT_PROF_DATA_CSV = REPO_ROOT / "cpe_ece_department" / "Prof Data.csv"
DEFAULT_MATH_CSV = REPO_ROOT / "cpe_ece_department" / "Math Dept.csv"
DEFAULT_BIO_CSV = REPO_ROOT / "cpe_ece_department" / "Biology Dept.csv"


def _optional_path_arg(value: str | None) -> Path | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    if raw.upper() in {"NONE", "NULL", "NUL"}:
        return None
    return Path(raw)


@dataclass(frozen=True)
class CsvRow:
    department_id: str
    academic_year: int
    year_level: int
    section_id: str
    base_course_code: str
    course_name: str
    curriculum_version: str | None
    semester: int
    is_lab: bool
    units: int
    pay_units: int | None
    lecture_hours: int
    lab_hours: int
    professor_tokens: tuple[str, ...]
    room_codes: tuple[str, ...]
    expected_student_count: int | None


@dataclass(frozen=True)
class ProfessorRecord:
    employee_id: str
    department_id: str | None
    linked_departments: frozenset[str]
    first_name: str
    last_name: str


def _load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _dump_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)


def _strip_markers(value: Any) -> str:
    return str(value or "").replace("*", "").strip()


def _normalize_spaces(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _normalize_name_token(value: Any) -> str:
    return _normalize_spaces(_strip_markers(value)).upper()


def _parse_int(value: Any) -> int | None:
    raw = _strip_markers(value)
    if not raw:
        return None
    try:
        return int(float(raw))
    except ValueError:
        return None


def _parse_bool(value: Any) -> bool:
    normalized = _strip_markers(value).lower()
    return normalized in {"1", "true", "y", "yes"}


def _parse_year_level(value: Any) -> int:
    match = re.search(r"(\d)", _strip_markers(value).lower())
    if not match:
        return 1
    try:
        return int(match.group(1))
    except ValueError:
        return 1


def _parse_semester(value: Any) -> int:
    normalized = _strip_markers(value).lower()
    if normalized in {"1", "1st", "first"}:
        return 1
    if normalized in {"2", "2nd", "second"}:
        return 2
    match = re.search(r"(\d)", normalized)
    if not match:
        return 1
    try:
        semester = int(match.group(1))
    except ValueError:
        return 1
    return semester if semester in {1, 2} else 1


def _parse_academic_year(value: Any) -> int:
    normalized = _strip_markers(value)
    match = re.match(r"^(\d{4})\s*[-/]\s*\d{4}$", normalized)
    if match:
        return int(match.group(1))
    parsed = _parse_int(normalized)
    if parsed is not None:
        return parsed
    return datetime.now(timezone.utc).year


def _normalize_course_code(base_code: str, course_name: str) -> str:
    code = _normalize_spaces(base_code)
    name = _normalize_spaces(course_name)
    if re.match(r"^track\s+[ab]$", code, flags=re.IGNORECASE):
        match = re.search(r"professional\s+elective\s+(\d+)", name, flags=re.IGNORECASE)
        if match:
            return f"{code}{match.group(1)}"
    return code


def _clean_room_token(value: Any) -> str | None:
    token = _strip_markers(value)
    if not token:
        return None
    if "(" in token and ")" in token:
        token = token.split("(", 1)[0].strip()
    token = re.sub(r"\s+", "_", token).strip(" ,;\t\r\n")
    return token or None


def _parse_room_codes(value: Any) -> tuple[str, ...]:
    raw = _strip_markers(value)
    if not raw:
        return ()
    seen: set[str] = set()
    result: list[str] = []
    for part in raw.split("/"):
        room_code = _clean_room_token(part)
        if not room_code or room_code in seen:
            continue
        seen.add(room_code)
        result.append(room_code)
    return tuple(result)


def _clean_section_id(value: Any) -> str:
    section = _normalize_spaces(_strip_markers(value))
    # Remove optional section suffix tags used in source CSVs.
    section = re.sub(r"(?:-)?(?:Af|Am|Ar|Ae)$", "", section, flags=re.IGNORECASE)
    return _normalize_spaces(section)


def _parse_professor_tokens(value: Any) -> tuple[str, ...]:
    raw = _strip_markers(value)
    if not raw:
        return ()
    seen: set[str] = set()
    tokens: list[str] = []
    for part in raw.split("/"):
        token = _normalize_spaces(part)
        if not token:
            continue
        key = token.upper()
        if key in seen:
            continue
        seen.add(key)
        tokens.append(token)
    return tuple(tokens)


def _read_csv_rows(path: Path, department_id: str) -> list[CsvRow]:
    if not path.exists():
        raise FileNotFoundError(f"Missing CSV: {path}")

    rows: list[CsvRow] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for raw in reader:
            course_code_raw = _strip_markers(raw.get("Course Code"))
            course_name_raw = _strip_markers(raw.get("Course Name"))
            base_code = _normalize_course_code(course_code_raw, course_name_raw)
            course_name = _normalize_spaces(course_name_raw)
            if not base_code or not course_name:
                continue

            lecture_hours = _parse_int(raw.get("Pay Units Lec")) or 0
            lab_hours = _parse_int(raw.get("Pay Units Lab "))
            if lab_hours is None:
                lab_hours = _parse_int(raw.get("Pay Units Lab")) or 0

            rows.append(
                CsvRow(
                    department_id=department_id,
                    academic_year=_parse_academic_year(raw.get("Academic Year")),
                    year_level=_parse_year_level(raw.get("Year Level")),
                    section_id=_clean_section_id(raw.get("Section")),
                    base_course_code=base_code,
                    course_name=course_name,
                    curriculum_version=_normalize_spaces(raw.get("Curriculum Version")) or None,
                    semester=_parse_semester(raw.get("Semester")),
                    is_lab=_parse_bool(raw.get("Lab")),
                    units=_parse_int(raw.get("Credit Units")) or 0,
                    pay_units=_parse_int(raw.get("Pay Units")),
                    lecture_hours=lecture_hours,
                    lab_hours=lab_hours,
                    professor_tokens=_parse_professor_tokens(raw.get("Professor Name")),
                    room_codes=_parse_room_codes(raw.get("Room")),
                    expected_student_count=_parse_int(raw.get("Number of Enlisted")),
                )
            )
    return rows


def _course_code_for(base_code: str, department_id: str, shared_codes: set[str]) -> tuple[str, str | None]:
    normalized = _normalize_spaces(base_code)
    if normalized in shared_codes:
        return f"{normalized}-{department_id}", normalized
    return normalized, None


def _parse_name_parts(value: Any) -> tuple[str, str]:
    token = _normalize_name_token(value)
    if not token:
        return "", ""
    if "," in token:
        last_name, first_name = [part.strip() for part in token.split(",", 1)]
        return last_name, first_name
    return token, ""


def _first_name_head(value: str) -> str:
    parts = value.split()
    return parts[0] if parts else ""


def _build_professor_records(snapshot: dict[str, Any]) -> list[ProfessorRecord]:
    linked_departments: dict[str, set[str]] = defaultdict(set)
    for item in snapshot.get("professor_departments", []):
        employee_id = _normalize_spaces(item.get("professor_employee_id"))
        department_id = _normalize_spaces(item.get("department_id"))
        if employee_id and department_id:
            linked_departments[employee_id].add(department_id)

    records: list[ProfessorRecord] = []
    for professor in snapshot.get("professors", []):
        employee_id = _normalize_spaces(professor.get("employee_id"))
        if not employee_id:
            continue
        home_department = _normalize_spaces(professor.get("department_id")) or None
        if home_department:
            linked_departments[employee_id].add(home_department)
        records.append(
            ProfessorRecord(
                employee_id=employee_id,
                department_id=home_department,
                linked_departments=frozenset(linked_departments.get(employee_id, set())),
                first_name=_normalize_name_token(professor.get("first_name")),
                last_name=_normalize_name_token(professor.get("last_name")),
            )
        )
    return records


def _match_professor_employee_id(
    token: str,
    department_id: str,
    professor_records: list[ProfessorRecord],
) -> str | None:
    last_name, first_name = _parse_name_parts(token)
    if not last_name:
        return None

    candidates = [record for record in professor_records if record.last_name == last_name]
    if not candidates:
        return None

    def rank(record: ProfessorRecord) -> tuple[int, int, int, str]:
        return (
            0 if department_id in record.linked_departments else 1,
            0 if record.department_id == department_id else 1,
            0 if first_name and record.first_name == first_name else 1,
            record.employee_id,
        )

    exact = [record for record in candidates if record.first_name == first_name]
    if exact:
        return sorted(exact, key=rank)[0].employee_id

    head = _first_name_head(first_name)
    prefix = [
        record
        for record in candidates
        if first_name
        and (
            record.first_name.startswith(first_name)
            or first_name.startswith(record.first_name)
            or (_first_name_head(record.first_name) and _first_name_head(record.first_name) == head)
        )
    ]
    if prefix:
        return sorted(prefix, key=rank)[0].employee_id

    if len(candidates) == 1:
        return candidates[0].employee_id

    linked = [record for record in candidates if department_id in record.linked_departments]
    if len(linked) == 1:
        return linked[0].employee_id

    return sorted(candidates, key=rank)[0].employee_id


def _build_courses(rows: list[CsvRow], shared_codes: set[str]) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    course_map: dict[str, dict[str, Any]] = {}
    course_departments: list[dict[str, Any]] = []

    for row in rows:
        course_code, original_code = _course_code_for(row.base_course_code, row.department_id, shared_codes)
        payload = {
            "course_code": course_code,
            "course_name": row.course_name or row.base_course_code,
            "year_level": int(row.year_level or 1),
            "is_lab": bool(row.is_lab),
            "units": int(row.units or 0) or 3,
            "pay_units": int(row.pay_units) if row.pay_units is not None else (int(row.units or 0) or 3),
            "lecture_hours": int(row.lecture_hours or 0),
            "lab_hours": int(row.lab_hours or 0),
            "description": "Synced from CPE/ECE department CSV",
        }
        if original_code is not None:
            payload["original_code"] = original_code

        existing = course_map.get(course_code)
        if existing is None:
            course_map[course_code] = payload
        else:
            existing["course_name"] = payload["course_name"] or existing.get("course_name")
            existing["year_level"] = max(int(existing.get("year_level") or 0), int(payload.get("year_level") or 0))
            existing["is_lab"] = bool(existing.get("is_lab") or payload.get("is_lab"))
            existing["units"] = max(int(existing.get("units") or 0), int(payload.get("units") or 0))
            existing["pay_units"] = max(int(existing.get("pay_units") or 0), int(payload.get("pay_units") or 0))
            existing["lecture_hours"] = max(int(existing.get("lecture_hours") or 0), int(payload.get("lecture_hours") or 0))
            existing["lab_hours"] = max(int(existing.get("lab_hours") or 0), int(payload.get("lab_hours") or 0))

        course_departments.append(
            {"course_code": course_code, "department_id": row.department_id, "is_primary": True}
        )

    deduped_departments: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in sorted(course_departments, key=lambda value: (value["department_id"], value["course_code"])):
        key = (item["course_code"], item["department_id"])
        if key in seen:
            continue
        seen.add(key)
        deduped_departments.append(item)

    return course_map, deduped_departments


def _build_course_rooms(rows: list[CsvRow], shared_codes: set[str]) -> list[dict[str, Any]]:
    allowed_rooms: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        course_code, _ = _course_code_for(row.base_course_code, row.department_id, shared_codes)
        for room_code in row.room_codes:
            if room_code not in allowed_rooms[course_code]:
                allowed_rooms[course_code].append(room_code)

    course_rooms: list[dict[str, Any]] = []
    for course_code in sorted(allowed_rooms):
        for room_code in allowed_rooms[course_code]:
            course_rooms.append(
                {
                    "course_code": course_code,
                    "room_code": room_code,
                    "meeting_type": "any",
                    "is_preferred": False,
                    "priority": 0,
                    "notes": None,
                }
            )
    return course_rooms


def _append_note(existing: str | None, addition: str | None) -> str | None:
    extra = _normalize_spaces(addition)
    if not extra:
        return existing
    current = _normalize_spaces(existing)
    if not current:
        return extra
    if extra in current:
        return current
    return f"{current}; {extra}"


def _build_offerings(
    rows: list[CsvRow],
    shared_codes: set[str],
    professor_records: list[ProfessorRecord],
    eligible_professors_by_course: dict[tuple[int, str], list[str]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    offerings: list[dict[str, Any]] = []
    offering_professors: list[dict[str, Any]] = []

    for row in rows:
        course_code, _ = _course_code_for(row.base_course_code, row.department_id, shared_codes)

        matched_professors: list[str] = []
        unresolved_tokens: list[str] = []
        for token in row.professor_tokens:
            employee_id = _match_professor_employee_id(token, row.department_id, professor_records)
            if employee_id is None:
                unresolved_tokens.append(token)
                continue
            if employee_id not in matched_professors:
                matched_professors.append(employee_id)

        assigned_professor_id = matched_professors[0] if matched_professors else None
        notes = None
        if unresolved_tokens:
            notes = "Unmatched CSV professor(s): " + ", ".join(unresolved_tokens)

        eligible_professors = list(
            eligible_professors_by_course.get(
                (int(row.semester), normalize_subject_code(row.base_course_code)),
                [],
            )
        )
        if assigned_professor_id and assigned_professor_id not in eligible_professors:
            eligible_professors.append(assigned_professor_id)
            eligible_professors.sort()
            notes = _append_note(
                notes,
                (
                    f"Assigned professor {assigned_professor_id} is not listed in "
                    f"Prof Data.csv subject mastery for {row.base_course_code} semester {int(row.semester)}"
                ),
            )

        offerings.append(
            {
                "course_code": course_code,
                "academic_year": int(row.academic_year),
                "semester": int(row.semester),
                "section_id": row.section_id,
                "department_id": row.department_id,
                "professor_employee_id": assigned_professor_id,
                "is_professor_locked": bool(assigned_professor_id),
                "locked_lecture_room_code": None,
                "locked_lab_room_code": None,
                "locked_lecture_timeslot": None,
                "locked_lab_timeslot": None,
                "lecture_pattern": None,
                "lab_pattern": None,
                "curriculum_note": row.curriculum_version,
                "expected_student_count": row.expected_student_count,
                "notes": notes,
            }
        )

        for employee_id in eligible_professors:
            offering_professors.append(
                {
                    "course_code": course_code,
                    "academic_year": int(row.academic_year),
                    "semester": int(row.semester),
                    "section_id": row.section_id,
                    "department_id": row.department_id,
                    "professor_employee_id": employee_id,
                }
            )

    merged_offerings: dict[tuple[int, int, str, str, str], dict[str, Any]] = {}
    for item in offerings:
        key = (
            int(item.get("academic_year") or 0),
            int(item.get("semester") or 0),
            str(item.get("department_id") or ""),
            str(item.get("section_id") or ""),
            str(item.get("course_code") or ""),
        )
        existing = merged_offerings.get(key)
        if existing is None:
            merged_offerings[key] = item
            continue

        if not existing.get("professor_employee_id") and item.get("professor_employee_id"):
            existing["professor_employee_id"] = item.get("professor_employee_id")
            existing["is_professor_locked"] = bool(item.get("is_professor_locked"))

        existing["expected_student_count"] = max(
            int(existing.get("expected_student_count") or 0),
            int(item.get("expected_student_count") or 0),
        ) or None
        existing["curriculum_note"] = existing.get("curriculum_note") or item.get("curriculum_note")
        existing["notes"] = _append_note(existing.get("notes"), item.get("notes"))

    deduped_offering_professors: list[dict[str, Any]] = []
    seen_offering_professors: set[tuple[int, int, str, str, str, str]] = set()
    for item in offering_professors:
        key = (
            int(item.get("academic_year") or 0),
            int(item.get("semester") or 0),
            str(item.get("department_id") or ""),
            str(item.get("section_id") or ""),
            str(item.get("course_code") or ""),
            str(item.get("professor_employee_id") or ""),
        )
        if key in seen_offering_professors:
            continue
        seen_offering_professors.add(key)
        deduped_offering_professors.append(item)

    offerings = list(merged_offerings.values())
    offering_professors = deduped_offering_professors

    offerings.sort(
        key=lambda item: (
            int(item.get("academic_year") or 0),
            int(item.get("semester") or 0),
            str(item.get("department_id") or ""),
            str(item.get("section_id") or ""),
            str(item.get("course_code") or ""),
        )
    )
    offering_professors.sort(
        key=lambda item: (
            int(item.get("academic_year") or 0),
            int(item.get("semester") or 0),
            str(item.get("department_id") or ""),
            str(item.get("section_id") or ""),
            str(item.get("course_code") or ""),
            str(item.get("professor_employee_id") or ""),
        )
    )
    return offerings, offering_professors


def sync_seed(
    *,
    seed_path: Path,
    cpe_csv: Path | None,
    ece_csv: Path | None,
    civil_csv: Path | None,
    math_csv: Path | None,
    bio_csv: Path | None,
    prof_data_csv: Path,
    out_path: Path | None,
) -> Path:
    snapshot = _load_json(seed_path)

    rows: list[CsvRow] = []
    if cpe_csv:
        rows.extend(_read_csv_rows(cpe_csv, "CPE"))
    if ece_csv:
        rows.extend(_read_csv_rows(ece_csv, "ECE"))
    if civil_csv:
        rows.extend(_read_csv_rows(civil_csv, "CE"))
    if math_csv:
        rows.extend(_read_csv_rows(math_csv, "MATH"))
    if bio_csv:
        rows.extend(_read_csv_rows(bio_csv, "BIO"))

    if not rows:
        raise ValueError(
            "No CSV inputs were provided. Pass at least one of --cpe, --ece, --civil, --math, or --bio."
        )

    target_departments = {row.department_id for row in rows}
    codes_by_department: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        codes_by_department[row.department_id].add(row.base_course_code)

    shared_codes: set[str] = set()
    department_code_sets = list(codes_by_department.values())
    for index, code_set in enumerate(department_code_sets):
        for other in department_code_sets[index + 1 :]:
            shared_codes.update(code_set.intersection(other))

    new_course_map, new_course_departments = _build_courses(rows, shared_codes)
    new_course_codes = set(new_course_map)
    professor_records = _build_professor_records(snapshot)
    mastery_records = load_subject_mastery_records(prof_data_csv)
    eligible_professors_by_course = build_eligible_professors_by_course(
        (
            (record.employee_id, record.first_name, record.last_name)
            for record in professor_records
        ),
        mastery_records,
    )
    new_course_rooms = _build_course_rooms(rows, shared_codes)
    new_offerings, new_offering_professors = _build_offerings(
        rows,
        shared_codes,
        professor_records,
        eligible_professors_by_course,
    )

    existing_course_departments = list(snapshot.get("course_departments") or [])
    old_target_codes = {
        _normalize_spaces(item.get("course_code"))
        for item in existing_course_departments
        if _normalize_spaces(item.get("department_id")) in target_departments and _normalize_spaces(item.get("course_code"))
    }
    non_target_codes = {
        _normalize_spaces(item.get("course_code"))
        for item in existing_course_departments
        if _normalize_spaces(item.get("department_id")) not in target_departments and _normalize_spaces(item.get("course_code"))
    }
    replaced_codes = old_target_codes.union(new_course_codes)

    kept_courses: dict[str, dict[str, Any]] = {}
    for course in snapshot.get("courses", []):
        course_code = _normalize_spaces(course.get("course_code"))
        if course_code in old_target_codes and course_code not in non_target_codes:
            continue
        kept_courses[course_code] = course

    kept_courses.update(new_course_map)
    snapshot["courses"] = [kept_courses[code] for code in sorted(kept_courses) if code]

    preserved_course_departments = [
        item
        for item in existing_course_departments
        if _normalize_spaces(item.get("department_id")) not in target_departments
    ]
    snapshot["course_departments"] = sorted(
        preserved_course_departments + new_course_departments,
        key=lambda item: (
            str(item.get("department_id") or ""),
            str(item.get("course_code") or ""),
        ),
    )

    snapshot["course_rooms"] = sorted(
        [
            item
            for item in snapshot.get("course_rooms", [])
            if _normalize_spaces(item.get("course_code")) not in replaced_codes
        ]
        + new_course_rooms,
        key=lambda item: (
            str(item.get("course_code") or ""),
            str(item.get("room_code") or ""),
            str(item.get("meeting_type") or ""),
        ),
    )

    snapshot["course_timeslots"] = [
        item
        for item in snapshot.get("course_timeslots", [])
        if _normalize_spaces(item.get("course_code")) not in replaced_codes
    ]

    snapshot["course_offerings"] = new_offerings + [
        item
        for item in snapshot.get("course_offerings", [])
        if _normalize_spaces(item.get("department_id")) not in target_departments
    ]
    snapshot["course_offerings"].sort(
        key=lambda item: (
            int(item.get("academic_year") or 0),
            int(item.get("semester") or 0),
            str(item.get("department_id") or ""),
            str(item.get("section_id") or ""),
            str(item.get("course_code") or ""),
        )
    )

    snapshot["course_offering_professors"] = new_offering_professors + [
        item
        for item in snapshot.get("course_offering_professors", [])
        if _normalize_spaces(item.get("department_id")) not in target_departments
    ]
    snapshot["course_offering_professors"].sort(
        key=lambda item: (
            int(item.get("academic_year") or 0),
            int(item.get("semester") or 0),
            str(item.get("department_id") or ""),
            str(item.get("section_id") or ""),
            str(item.get("course_code") or ""),
            str(item.get("professor_employee_id") or ""),
        )
    )

    snapshot.setdefault("meta", {})["exported_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    snapshot["meta"]["include_solver_outputs"] = bool(snapshot.get("meta", {}).get("include_solver_outputs", False))

    destination = out_path or seed_path
    _dump_json(destination, snapshot)
    return destination


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", default=str(DEFAULT_SEED_PATH), help="Input seed snapshot JSON path")
    parser.add_argument("--cpe", default=str(DEFAULT_CPE_CSV), help="CPE CSV path")
    parser.add_argument("--ece", default=str(DEFAULT_ECE_CSV), help="ECE CSV path")
    parser.add_argument("--civil", default="", help="Civil CSV path (optional)")
    parser.add_argument("--math", default="", help="Math CSV path (optional)")
    parser.add_argument("--bio", default="", help="Biology CSV path (optional)")
    parser.add_argument("--prof-data", default=str(DEFAULT_PROF_DATA_CSV), help="Prof Data.csv path")
    parser.add_argument("--out", default="", help="Output path (defaults to overwrite seed)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    output_path = sync_seed(
        seed_path=Path(args.seed),
        cpe_csv=_optional_path_arg(args.cpe),
        ece_csv=_optional_path_arg(args.ece),
        civil_csv=_optional_path_arg(args.civil),
        math_csv=_optional_path_arg(args.math),
        bio_csv=_optional_path_arg(args.bio),
        prof_data_csv=Path(args.prof_data),
        out_path=Path(args.out) if args.out else None,
    )
    print(f"Wrote synced seed snapshot: {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())