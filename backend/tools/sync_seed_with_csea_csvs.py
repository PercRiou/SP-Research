"""Sync backend/seed_data/final_seed_snapshot.json with department CSVs.

Goal
- Make the seed snapshot align with:
  - backend/seed_data/csea_department/CPE_dept.csv
  - backend/seed_data/csea_department/ECE_dept.csv
    - cpe_ece_department/Archi Dept.csv
- Do NOT modify snapshot['timeslots'] (guideline).

CSV room parsing rules (per user guidance)
- A '/' indicates alternative rooms for the course.
- A string inside parentheses '()' is an alias for the same room and is ignored for room_code.

Notes
- This script updates snapshot master data that depends on those CSVs:
  - professors (and clears professor_timeslots)
  - courses
  - course_departments
  - course_offerings
  - course_rooms

It keeps other arrays (departments, rooms, timeslots, custodians, room_department, violation_rules) as-is.

Run from repo root:
  python backend/tools/sync_seed_with_csea_csvs.py

Optionally write to a different file:
    python backend/tools/sync_seed_with_csea_csvs.py --out backend/seed_data/final_seed_snapshot.json
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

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
DEFAULT_CPE_CSV = REPO_ROOT / "backend" / "seed_data" / "csea_department" / "CPE_dept.csv"
DEFAULT_ECE_CSV = REPO_ROOT / "backend" / "seed_data" / "csea_department" / "ECE_dept.csv"
DEFAULT_ARCH_CSV = REPO_ROOT / "cpe_ece_department" / "Archi Dept.csv"
DEFAULT_PROF_DATA_CSV = REPO_ROOT / "cpe_ece_department" / "Prof Data.csv"


def _load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _dump_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)


def _norm_header(s: str) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip())


def _normalize_spaces(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip())


def _parse_int(value: Any) -> int | None:
    s = str(value or "").strip()
    if not s:
        return None
    try:
        return int(float(s))
    except Exception:
        return None


def _parse_bool(value: Any) -> bool:
    s = str(value or "").strip().lower()
    if s in {"yes", "y", "true", "1"}:
        return True
    if s in {"no", "n", "false", "0"}:
        return False
    return False


def _parse_year_level(value: Any) -> int:
    s = str(value or "").strip().lower()
    m = re.search(r"(\d)", s)
    if m:
        try:
            return int(m.group(1))
        except Exception:
            pass
    return 1


def _parse_semester(value: Any) -> int:
    s = str(value or "").strip().lower()
    if s in {"1", "1st", "first"}:
        return 1
    if s in {"2", "2nd", "second"}:
        return 2
    # Try to pick up a leading digit
    m = re.search(r"(\d)", s)
    if m:
        try:
            d = int(m.group(1))
            if d in (1, 2):
                return d
        except Exception:
            pass
    return 1


def _parse_academic_year(value: Any) -> int:
    """Map '2025-2026' -> 2025 (start year)."""
    s = str(value or "").strip()
    m = re.match(r"^(\d{4})\s*[-/]\s*\d{4}$", s)
    if m:
        return int(m.group(1))
    y = _parse_int(s)
    return int(y or 0) or datetime.now().year


def _clean_room_token(token: str) -> str | None:
    t = str(token or "").strip()
    if not t:
        return None
    # Remove alias in parentheses
    if "(" in t and ")" in t:
        t = t.split("(", 1)[0].strip()
    # Normalize whitespace -> underscore (matches existing seed room_code style)
    t = re.sub(r"\s+", "_", t)
    # Drop stray trailing punctuation
    t = t.strip(" ,;\t\r\n")
    return t or None


def _parse_room_alternatives(room_raw: Any) -> list[str]:
    s = str(room_raw or "").strip()
    if not s:
        return []
    parts = [p.strip() for p in s.split("/")]
    out: list[str] = []
    for p in parts:
        code = _clean_room_token(p)
        if code:
            out.append(code)
    # preserve order but unique
    seen: set[str] = set()
    uniq: list[str] = []
    for rc in out:
        if rc in seen:
            continue
        seen.add(rc)
        uniq.append(rc)
    return uniq


@dataclass(frozen=True)
class CsvRow:
    dept_id: str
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
    professor_raw: str | None
    room_raw: str | None
    expected_student_count: int | None


def _strip_cell_markers(value: Any) -> Any:
    if isinstance(value, str):
        return value.replace("*", "").strip()
    return value


def _normalize_course_code(base_code: str, course_name: str) -> str:
    # Handle "Track A" + "Professional Elective 1" -> "Track A1"
    bc = str(base_code or "").strip()
    cn = str(course_name or "").strip()
    if re.match(r"^track\s+[ab]$", bc, flags=re.IGNORECASE):
        m = re.search(r"professional\s+elective\s+(\d+)", cn, flags=re.IGNORECASE)
        if m:
            return f"{bc}{m.group(1)}".replace("  ", " ").strip()
    return bc


def _split_professor_tokens(raw: str | None) -> list[str]:
    if not raw:
        return []
    s = str(raw).strip()
    if not s:
        return []
    parts = [re.sub(r"\s+", " ", p.strip()) for p in s.split("/")]
    parts = [p for p in parts if p]
    # Preserve order but unique
    seen: set[str] = set()
    out: list[str] = []
    for p in parts:
        k = p.upper()
        if k in seen:
            continue
        seen.add(k)
        out.append(p)
    return out


def _parse_professor_token(token: str) -> tuple[str | None, str | None] | None:
    s = re.sub(r"\s+", " ", str(token or "").strip())
    if not s:
        return None
    # Expected: "LAST, FIRST ..."
    if "," in s:
        last, first = s.split(",", 1)
        last = re.sub(r"\s+", " ", last.strip())
        first = re.sub(r"\s+", " ", first.strip())
        if not last:
            return None
        return (first or "Faculty", last)
    # Fallback: whole string as last name
    return ("Faculty", s)


def _make_employee_id(dept_id: str, last_name: str, *, used: set[str]) -> str:
    base_last = re.sub(r"[^A-Za-z0-9]", "", last_name).upper() or "FACULTY"
    base = f"{dept_id}_{base_last}"[:20]
    emp = base
    i = 2
    while emp in used or len(emp) > 20:
        suffix = str(i)
        emp = (base[: max(1, 20 - (len(suffix) + 1))] + "_" + suffix)[:20]
        i += 1
    used.add(emp)
    return emp


def _read_department_csv(path: Path, dept_id: str) -> list[CsvRow]:
    if not path.exists():
        raise FileNotFoundError(f"Missing CSV: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            return []
        # Normalize fieldnames (strip weird spacing)
        field_map = {name: _norm_header(name) for name in reader.fieldnames}

        rows: list[CsvRow] = []
        for raw in reader:
            r = {field_map.get(k, k): _strip_cell_markers(v) for k, v in raw.items()}

            academic_year = _parse_academic_year(r.get("Academic Year"))
            year_level = _parse_year_level(r.get("Year Level"))
            section_id = str(r.get("Section") or "").strip()

            base_code_raw = str(r.get("Course Code") or "").strip()
            course_name = str(r.get("Course Name") or "").strip()
            base_code = _normalize_course_code(base_code_raw, course_name)

            if not base_code:
                # Skip malformed rows
                continue

            semester = _parse_semester(r.get("Semester"))
            is_lab = _parse_bool(r.get("Lab"))

            units = _parse_int(r.get("Credit Units")) or 0
            pay_units = _parse_int(r.get("Pay Units"))
            lecture_hours = _parse_int(r.get("Pay Units Lec")) or 0
            lab_hours = _parse_int(r.get("Pay Units Lab"))
            if lab_hours is None:
                # Some headers have trailing spaces
                lab_hours = _parse_int(r.get("Pay Units Lab ")) or 0

            curriculum_version = str(r.get("Curriculum Version") or "").strip() or None

            professor_raw = str(r.get("Professor Name") or "").strip() or None
            room_raw = str(r.get("Room") or "").strip() or None
            expected_student_count = _parse_int(r.get("Number of Enlisted"))

            rows.append(
                CsvRow(
                    dept_id=dept_id,
                    academic_year=academic_year,
                    year_level=year_level,
                    section_id=section_id,
                    base_course_code=base_code,
                    course_name=course_name,
                    curriculum_version=curriculum_version,
                    semester=semester,
                    is_lab=is_lab,
                    units=units,
                    pay_units=pay_units,
                    lecture_hours=lecture_hours,
                    lab_hours=lab_hours,
                    professor_raw=professor_raw,
                    room_raw=room_raw,
                    expected_student_count=expected_student_count,
                )
            )

    return rows


def _course_code_for(base_code: str, dept_id: str, *, shared_codes: set[str]) -> tuple[str, str | None]:
    base = str(base_code).strip()
    if base in shared_codes:
        return f"{base}-{dept_id}", base
    return base, None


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


def sync_seed(
    *,
    seed_path: Path,
    cpe_csv: Path,
    ece_csv: Path,
    arch_csv: Path | None,
    prof_data_csv: Path,
    out_path: Path | None,
) -> Path:
    snapshot = _load_json(seed_path)

    timeslots_before = json.dumps(snapshot.get("timeslots", []), sort_keys=True)

    cpe_rows = _read_department_csv(cpe_csv, "CPE")
    ece_rows = _read_department_csv(ece_csv, "ECE")
    arch_rows = _read_department_csv(arch_csv, "ARCH") if arch_csv else []
    all_rows = cpe_rows + ece_rows + arch_rows

    base_codes_by_dept: dict[str, set[str]] = {}
    for r in all_rows:
        base_codes_by_dept.setdefault(r.dept_id, set()).add(r.base_course_code)

    shared_codes: set[str] = set()
    dept_sets = list(base_codes_by_dept.values())
    for index, codes in enumerate(dept_sets):
        for other_codes in dept_sets[index + 1 :]:
            shared_codes.update(codes.intersection(other_codes))

    # ------------------------------------------------------------------
    # Professors
    # ------------------------------------------------------------------
    used_emp_ids: set[str] = set()
    professors: list[dict[str, Any]] = []
    # Keyed by (dept_id, normalized professor token)
    professor_emp_by_key: dict[tuple[str, str], str] = {}

    for r in all_rows:
        for token in _split_professor_tokens(r.professor_raw):
            parsed = _parse_professor_token(token)
            if not parsed:
                continue
            first_name, last_name = parsed
            if not last_name:
                continue

            key = (r.dept_id, token.strip().upper())
            if key in professor_emp_by_key:
                continue

            emp_id = _make_employee_id(r.dept_id, last_name, used=used_emp_ids)
            professor_emp_by_key[key] = emp_id
            professors.append(
                {
                    "employee_id": emp_id,
                    "first_name": first_name or "Faculty",
                    "last_name": last_name,
                    "department_id": r.dept_id,
                    "max_teaching_units": 27,
                    "min_teaching_units": 18,
                    "max_consecutive_classes": 3,
                    "notes": "Synced from department CSV",
                }
            )

    professors.sort(key=lambda p: (str(p.get("department_id")), str(p.get("last_name")), str(p.get("employee_id"))))

    mastery_records = load_subject_mastery_records(prof_data_csv)
    eligible_professors_by_course = build_eligible_professors_by_course(
        (
            (professor.get("employee_id") or "", professor.get("first_name") or "", professor.get("last_name") or "")
            for professor in professors
        ),
        mastery_records,
    )

    # Clear professor_timeslots to avoid dangling references
    snapshot["professors"] = professors
    snapshot["professor_timeslots"] = []

    # ------------------------------------------------------------------
    # Courses + departments
    # ------------------------------------------------------------------
    course_by_code: dict[str, dict[str, Any]] = {}
    course_departments: list[dict[str, Any]] = []

    for r in all_rows:
        course_code, original_code = _course_code_for(r.base_course_code, r.dept_id, shared_codes=shared_codes)

        # Choose max hours/units if duplicates occur for same course_code
        existing = course_by_code.get(course_code)
        payload = {
            "course_code": course_code,
            "course_name": r.course_name or r.base_course_code,
            "year_level": int(r.year_level or 1),
            "is_lab": bool(r.is_lab),
            "units": int(r.units or 0) or 3,
            "pay_units": int(r.pay_units) if r.pay_units is not None else (int(r.units or 0) or 3),
            "lecture_hours": int(r.lecture_hours or 0),
            "lab_hours": int(r.lab_hours or 0),
            "description": "Synced from department CSV",
        }
        if original_code is not None:
            payload["original_code"] = original_code

        if existing is None:
            course_by_code[course_code] = payload
        else:
            # Keep deterministic but merge with "largest" values
            existing["course_name"] = payload["course_name"] or existing.get("course_name")
            existing["year_level"] = int(payload["year_level"] or existing.get("year_level") or 1)
            existing["is_lab"] = bool(payload["is_lab"] or existing.get("is_lab") or False)
            existing["units"] = max(int(existing.get("units") or 0), int(payload.get("units") or 0))
            existing["pay_units"] = max(int(existing.get("pay_units") or 0), int(payload.get("pay_units") or 0))
            existing["lecture_hours"] = max(int(existing.get("lecture_hours") or 0), int(payload.get("lecture_hours") or 0))
            existing["lab_hours"] = max(int(existing.get("lab_hours") or 0), int(payload.get("lab_hours") or 0))

        course_departments.append({"course_code": course_code, "department_id": r.dept_id, "is_primary": True})

    # Dedupe course_departments
    seen_cd: set[tuple[str, str]] = set()
    cd_out: list[dict[str, Any]] = []
    for cd in course_departments:
        key = (str(cd.get("course_code")), str(cd.get("department_id")))
        if key in seen_cd:
            continue
        seen_cd.add(key)
        cd_out.append(cd)

    snapshot["courses"] = [course_by_code[k] for k in sorted(course_by_code.keys())]
    snapshot["course_departments"] = sorted(cd_out, key=lambda cd: (str(cd.get("department_id")), str(cd.get("course_code"))))

    # ------------------------------------------------------------------
    # Course rooms (allowed rooms)
    # ------------------------------------------------------------------
    # Build room existence set from seed
    existing_room_codes = {str(rm.get("room_code")) for rm in (snapshot.get("rooms") or []) if rm.get("room_code")}

    course_rooms: list[dict[str, Any]] = []
    allowed_rooms_by_course: dict[str, list[str]] = {}

    for r in all_rows:
        course_code, _ = _course_code_for(r.base_course_code, r.dept_id, shared_codes=shared_codes)
        room_codes = _parse_room_alternatives(r.room_raw)
        if not room_codes:
            continue
        allowed_rooms_by_course.setdefault(course_code, [])
        for rc in room_codes:
            if rc not in allowed_rooms_by_course[course_code]:
                allowed_rooms_by_course[course_code].append(rc)

    missing_rooms = sorted({rc for codes in allowed_rooms_by_course.values() for rc in codes if rc not in existing_room_codes})
    if missing_rooms:
        # Best-effort: create missing rooms with minimal defaults.
        rooms = list(snapshot.get("rooms") or [])
        for rc in missing_rooms:
            rooms.append(
                {
                    "room_code": rc,
                    "room_name": rc.replace("_", " "),
                    "capacity": 40,
                    "is_lab": bool(re.search(r"lab", rc, flags=re.IGNORECASE)),
                    "custodian_employee_id": None,
                    "notes": "Auto-added from department CSV sync",
                }
            )
        snapshot["rooms"] = sorted(rooms, key=lambda rm: str(rm.get("room_code")))
        # Update set
        existing_room_codes = {str(rm.get("room_code")) for rm in (snapshot.get("rooms") or []) if rm.get("room_code")}

    for course_code, room_codes in allowed_rooms_by_course.items():
        for rc in room_codes:
            course_rooms.append(
                {
                    "course_code": course_code,
                    "room_code": rc,
                    "meeting_type": "any",
                    "is_preferred": False,
                    "priority": 0,
                    "notes": None,
                }
            )

    snapshot["course_rooms"] = sorted(course_rooms, key=lambda cr: (str(cr.get("course_code")), str(cr.get("room_code")), str(cr.get("meeting_type"))))

    # ------------------------------------------------------------------
    # Offerings
    # ------------------------------------------------------------------
    offerings: list[dict[str, Any]] = []
    offering_professors: list[dict[str, Any]] = []

    for r in all_rows:
        course_code, _ = _course_code_for(r.base_course_code, r.dept_id, shared_codes=shared_codes)

        tokens = _split_professor_tokens(r.professor_raw)
        professor_employee_id: str | None = None
        is_locked = False
        notes: str | None = None
        if tokens:
            # Leftmost is assigned
            assigned_token = tokens[0]
            professor_employee_id = professor_emp_by_key.get((r.dept_id, assigned_token.strip().upper()))
            is_locked = professor_employee_id is not None

        eligible_professors = list(
            eligible_professors_by_course.get(
                (int(r.semester), normalize_subject_code(r.base_course_code)),
                [],
            )
        )
        if professor_employee_id and professor_employee_id not in eligible_professors:
            eligible_professors.append(professor_employee_id)
            eligible_professors.sort()
            notes = _append_note(
                notes,
                (
                    f"Assigned professor {professor_employee_id} is not listed in "
                    f"Prof Data.csv subject mastery for {r.base_course_code} semester {int(r.semester)}"
                ),
            )

        for peid in eligible_professors:
            offering_professors.append(
                {
                    "course_code": course_code,
                    "academic_year": int(r.academic_year),
                    "semester": int(r.semester),
                    "section_id": str(r.section_id or "").strip(),
                    "department_id": r.dept_id,
                    "professor_employee_id": peid,
                }
            )

        offerings.append(
            {
                "course_code": course_code,
                "academic_year": int(r.academic_year),
                "semester": int(r.semester),
                "section_id": str(r.section_id or "").strip(),
                "department_id": r.dept_id,
                "professor_employee_id": professor_employee_id,
                "is_professor_locked": bool(is_locked),
                "locked_lecture_room_code": None,
                "locked_lab_room_code": None,
                "locked_lecture_timeslot": None,
                "locked_lab_timeslot": None,
                "lecture_pattern": None,
                "lab_pattern": None,
                "curriculum_note": str(r.curriculum_version) if r.curriculum_version is not None else None,
                "expected_student_count": r.expected_student_count,
                "notes": notes,
            }
        )

    snapshot["course_offerings"] = sorted(
        offerings,
        key=lambda o: (
            int(o.get("academic_year") or 0),
            int(o.get("semester") or 0),
            str(o.get("department_id") or ""),
            str(o.get("section_id") or ""),
            str(o.get("course_code") or ""),
        ),
    )

    snapshot["course_offering_professors"] = sorted(
        offering_professors,
        key=lambda cop: (
            int(cop.get("academic_year") or 0),
            int(cop.get("semester") or 0),
            str(cop.get("department_id") or ""),
            str(cop.get("section_id") or ""),
            str(cop.get("course_code") or ""),
            str(cop.get("professor_employee_id") or ""),
        ),
    )

    # Preserve timeslots exactly
    timeslots_after = json.dumps(snapshot.get("timeslots", []), sort_keys=True)
    if timeslots_before != timeslots_after:
        raise RuntimeError("Refusing to write: snapshot['timeslots'] changed")

    snapshot.setdefault("meta", {})["exported_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    snapshot["meta"]["include_solver_outputs"] = bool(snapshot.get("meta", {}).get("include_solver_outputs", False))

    final_out = out_path or seed_path
    _dump_json(final_out, snapshot)
    return final_out


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--seed", default=str(DEFAULT_SEED_PATH), help="Input seed snapshot JSON path")
    p.add_argument("--cpe", default=str(DEFAULT_CPE_CSV), help="CPE CSV path")
    p.add_argument("--ece", default=str(DEFAULT_ECE_CSV), help="ECE CSV path")
    p.add_argument("--arch", default=str(DEFAULT_ARCH_CSV), help="Architecture CSV path")
    p.add_argument("--prof-data", default=str(DEFAULT_PROF_DATA_CSV), help="Prof Data.csv path")
    p.add_argument("--out", default="", help="Output path (defaults to overwrite seed)")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)

    seed = Path(args.seed)
    cpe = Path(args.cpe)
    ece = Path(args.ece)
    arch = Path(args.arch) if args.arch else None
    prof_data = Path(args.prof_data)
    out = Path(args.out) if args.out else None

    out_path = sync_seed(
        seed_path=seed,
        cpe_csv=cpe,
        ece_csv=ece,
        arch_csv=arch,
        prof_data_csv=prof_data,
        out_path=out,
    )
    print(f"Wrote synced seed snapshot: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
