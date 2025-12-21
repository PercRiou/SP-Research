from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Optional


def _repo_root() -> Path:
    # backend/verify_cpe_ece_csv_vs_api.py -> repo root
    return Path(__file__).resolve().parents[1]


def _pick_csv_dir(explicit: Optional[str]) -> Path:
    if explicit:
        return Path(explicit).resolve()

    repo_root = _repo_root()
    repo_dir = repo_root / "cpe_ece_department"
    bundled_dir = Path(__file__).resolve().parent / "seed_data" / "cpe_ece_department"

    if repo_dir.exists():
        return repo_dir
    return bundled_dir


def _norm_key(key: str) -> str:
    return " ".join(str(key).strip().lower().split())


def _get(row: dict[str, Any], *names: str) -> str:
    if not row:
        return ""
    norm = {_norm_key(k): v for k, v in row.items()}
    for name in names:
        k = _norm_key(name)
        if k in norm:
            return str(norm[k] if norm[k] is not None else "").strip()
    return ""


def _boolish(value: str) -> Optional[bool]:
    s = str(value or "").strip().lower()
    if not s:
        return None
    if s in {"yes", "y", "true", "1"}:
        return True
    if s in {"no", "n", "false", "0"}:
        return False
    return None


def _parse_year_level(value: str) -> Optional[int]:
    s = str(value or "").strip()
    if not s:
        return None
    # Accept "1", "1st Year", "2nd", etc.
    digits = "".join(ch for ch in s if ch.isdigit())
    if not digits:
        return None
    try:
        return int(digits)
    except ValueError:
        return None


def _parse_semester(value: str) -> Optional[int]:
    s = str(value or "").strip().lower()
    if not s:
        return None
    if s in {"1", "1st", "first", "sem1", "semester 1"}:
        return 1
    if s in {"2", "2nd", "second", "sem2", "semester 2"}:
        return 2
    # Anything else (e.g., "summer", "elective") is treated as non-seedable.
    try:
        n = int(float(s))
        return n
    except ValueError:
        return None


def _normalize_course_code(
    raw_code: str,
    *,
    dept_id: str,
    course_name: str,
    year_level: Optional[int],
    semester: Optional[int],
) -> str:
    code_raw = str(raw_code or "").strip()
    name_raw = str(course_name or "").strip()

    if "track" in code_raw.lower():
        num = ""
        m = re.search(r"(\d+)", name_raw)
        if m:
            num = m.group(1)
        sem = semester if semester in {1, 2} else 0
        yl = int(year_level) if year_level is not None else 0
        base = f"{dept_id}PE{num or 'X'}Y{yl}S{int(sem)}"
        base = re.sub(r"[^A-Za-z0-9]+", "", base).upper()
        return base[:20] if len(base) > 20 else base

    code = re.sub(r"\s+", "", code_raw).upper()
    code = re.sub(r"[^A-Z0-9_]+", "", code)
    return (code[:20] if len(code) > 20 else code) or "COURSE"


def _read_csv(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader)


def _http_get_json(url: str, *, timeout: float = 30.0) -> Any:
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8")
        return json.loads(body)


def _extract_items(payload: Any) -> list[dict[str, Any]]:
    # API patterns seen in this repo:
    # - {"Items": [...], "Count": n}
    # - {"value": [...], "Count": n}
    # - [...] directly
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for key in ("Items", "items", "value", "data"):
            val = payload.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
    return []


@dataclass(frozen=True)
class Diff:
    missing: list[str]
    extra: list[str]


def _diff(expected: Iterable[str], actual: Iterable[str]) -> Diff:
    exp = {e for e in expected if e}
    act = {a for a in actual if a}
    missing = sorted(exp - act)
    extra = sorted(act - exp)
    return Diff(missing=missing, extra=extra)


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Compare seeded DB data (via API) against the CPE/ECE CSV inputs")
    parser.add_argument("--api-base", default="http://localhost:8000/api", help="API base URL, default: http://localhost:8000/api")
    parser.add_argument("--csv-dir", default=None, help="CSV directory (defaults to repo cpe_ece_department/ or backend/seed_data fallback)")
    args = parser.parse_args(argv)

    csv_dir = _pick_csv_dir(args.csv_dir)
    if not csv_dir.exists():
        print(f"CSV dir not found: {csv_dir}")
        return 2

    rooms_csv = csv_dir / "ECE-CPE Department - Rooms _ Custodians.csv"
    if not rooms_csv.exists():
        rooms_csv = csv_dir / "room.csv"

    curriculum_files = {
        ("ECE", "new"): csv_dir / "new ece curriculum.csv",
        ("ECE", "old"): csv_dir / "old ece curriculum.csv",
        ("CPE", "new"): csv_dir / "new cpe curriculum.csv",
        ("CPE", "old"): csv_dir / "old cpe curriculum.csv",
    }

    missing_files = [str(p) for p in [rooms_csv, *curriculum_files.values()] if not Path(p).exists()]
    if missing_files:
        print("Missing expected CSV files:")
        for p in missing_files:
            print(f"- {p}")
        return 2

    print(f"CSV dir: {csv_dir}")
    print(f"Rooms CSV: {rooms_csv.name}")

    # Load expected from CSV
    room_rows = _read_csv(rooms_csv)
    expected_room_names = [
        _get(r, "Room Name", "room_name", "Room")
        for r in room_rows
        if _get(r, "Room Name", "room_name", "Room")
    ]

    expected_room_lab: dict[str, Optional[bool]] = {}
    for r in room_rows:
        name = _get(r, "Room Name", "room_name", "Room")
        if not name:
            continue
        expected_room_lab[name] = _boolish(_get(r, "Lab?", "lab", "is_lab"))

    expected_course_codes: set[str] = set()
    ignored_course_codes: set[str] = set()  # non-numeric year level (e.g., Elective)
    non_offerable_course_codes: set[str] = set()  # numeric year, but semester not 1/2 (e.g., Summer)
    expected_curriculum_versions: set[tuple[str, str]] = set()  # (dept, version_year)

    for (dept, tag), path in curriculum_files.items():
        rows = _read_csv(path)
        for row in rows:
            code_raw = _get(row, "Course Code", "course_code", "Course")
            course_name = _get(row, "Course Name", "course_name", "Course Title", "Course")

            if not code_raw or code_raw.strip() in {"-", "(missing)", "missing"}:
                continue

            year_level_raw = _get(row, "Year Level", "year_level")
            semester_raw = _get(row, "Semester", "Sem", "semester")
            year_level = _parse_year_level(year_level_raw)
            semester = _parse_semester(semester_raw)

            code = _normalize_course_code(
                code_raw,
                dept_id=dept,
                course_name=course_name,
                year_level=year_level,
                semester=semester,
            )

            if not code or code == "COURSE":
                continue

            # Match seeder behavior:
            # - Non-numeric year levels (often "Elective") are skipped entirely.
            # - Non-1/2 semesters (often "Summer") can still create Course records,
            #   but won't produce offerings.
            if code:
                if year_level is None:
                    ignored_course_codes.add(code)
                else:
                    expected_course_codes.add(code)
                    if semester not in {1, 2}:
                        non_offerable_course_codes.add(code)

            version = _get(row, "Curriculum version", "curriculum version", "version_year", "Version")
            version = version.strip()
            if version and version.isdigit():
                expected_curriculum_versions.add((dept, version))

    # Load actual from API
    try:
        rooms_payload = _http_get_json(f"{args.api_base}/rooms")
        courses_payload = _http_get_json(f"{args.api_base}/courses")
        # Curriculum router is mounted at /api/curriculum
        curricula_payload = _http_get_json(f"{args.api_base}/curriculum")
    except urllib.error.HTTPError as e:
        print(f"API error: {e.code} {e.reason}")
        try:
            print(e.read().decode("utf-8"))
        except Exception:
            pass
        return 2
    except Exception as e:
        print(f"API error: {e}")
        return 2

    rooms = _extract_items(rooms_payload)
    courses = _extract_items(courses_payload)
    curricula = _extract_items(curricula_payload)

    actual_room_names = [str(r.get("room_name") or "").strip() for r in rooms]
    actual_course_codes = [str(c.get("course_code") or "").strip() for c in courses]

    actual_curriculum_versions: set[tuple[str, str]] = set()
    for cv in curricula:
        dept_id = str(cv.get("department_id") or cv.get("dept_id") or "").strip()
        version_year = str(cv.get("version_year") or "").strip()
        if dept_id and version_year:
            actual_curriculum_versions.add((dept_id, version_year))

    # Rooms comparison
    rooms_diff = _diff(expected_room_names, actual_room_names)
    print("\nROOMS")
    print(f"- CSV: {len(set(expected_room_names))} unique")
    print(f"- API: {len(set(actual_room_names))} unique")
    if rooms_diff.missing:
        print(f"- Missing in DB: {len(rooms_diff.missing)}")
        for name in rooms_diff.missing[:20]:
            print(f"  - {name}")
        if len(rooms_diff.missing) > 20:
            print("  - ...")
    if rooms_diff.extra:
        print(f"- Extra in DB (not in CSV): {len(rooms_diff.extra)}")
        for name in rooms_diff.extra[:20]:
            print(f"  - {name}")
        if len(rooms_diff.extra) > 20:
            print("  - ...")

    # Check room lab flags where names match
    mismatched_lab = []
    actual_room_lab = {str(r.get("room_name") or "").strip(): r.get("is_lab") for r in rooms}
    for name, expected_lab in expected_room_lab.items():
        if name not in actual_room_lab:
            continue
        if expected_lab is None:
            continue
        actual_lab = actual_room_lab.get(name)
        if isinstance(actual_lab, bool) and actual_lab != expected_lab:
            mismatched_lab.append((name, expected_lab, actual_lab))

    if mismatched_lab:
        print(f"- Lab flag mismatches: {len(mismatched_lab)}")
        for name, exp, act in mismatched_lab[:20]:
            print(f"  - {name}: CSV={exp} API={act}")
        if len(mismatched_lab) > 20:
            print("  - ...")

    # Courses comparison
    courses_diff = _diff(expected_course_codes, actual_course_codes)
    print("\nCOURSES")
    print(f"- CSV: {len(expected_course_codes)} unique course_code")
    print(f"- API: {len(set(actual_course_codes))} unique course_code")

    if ignored_course_codes:
        ignored_sorted = sorted(ignored_course_codes)
        print(
            f"- Ignored (non-seedable rows like electives/summer): {len(ignored_sorted)} unique course_code "
            f"(example: {ignored_sorted[0]!r})"
        )

    if non_offerable_course_codes:
        non_offer_sorted = sorted(non_offerable_course_codes)
        print(
            f"- Note: {len(non_offer_sorted)} courses have non-1/2 semesters in CSV (e.g., Summer) "
            f"and are expected as Courses but not as Offerings (example: {non_offer_sorted[0]!r})"
        )

    suspicious_csv_codes = sorted([c for c in expected_course_codes if any(ch in c for ch in [" ", "\t", "\n"])])
    if suspicious_csv_codes:
        print(f"- Note: {len(suspicious_csv_codes)} CSV course codes contain whitespace (may indicate CSV issues). Example: {suspicious_csv_codes[0]!r}")

    if courses_diff.missing:
        print(f"- Missing in DB: {len(courses_diff.missing)}")
        for code in courses_diff.missing[:30]:
            print(f"  - {code}")
        if len(courses_diff.missing) > 30:
            print("  - ...")

    if courses_diff.extra:
        print(f"- Extra in DB (not in CSV): {len(courses_diff.extra)}")
        for code in courses_diff.extra[:30]:
            print(f"  - {code}")
        if len(courses_diff.extra) > 30:
            print("  - ...")

    # Curriculum versions comparison
    expected_cv = expected_curriculum_versions
    missing_cv = sorted(expected_cv - actual_curriculum_versions)
    extra_cv = sorted(actual_curriculum_versions - expected_cv)

    print("\nCURRICULUM VERSIONS")
    print(f"- CSV expects: {len(expected_cv)} (dept_id, version_year)")
    print(f"- API has: {len(actual_curriculum_versions)} (dept_id, version_year)")
    if missing_cv:
        print(f"- Missing in DB: {len(missing_cv)}")
        for dept, year in missing_cv:
            print(f"  - {dept} {year}")
    if extra_cv:
        print(f"- Extra in DB (not in CSV): {len(extra_cv)}")
        for dept, year in extra_cv:
            print(f"  - {dept} {year}")

    ok = not (rooms_diff.missing or rooms_diff.extra or mismatched_lab or courses_diff.missing or courses_diff.extra or missing_cv or extra_cv)
    if ok:
        print("\nOK: API data matches CSV for rooms/courses/curriculum versions.")
        return 0

    print("\nNOT OK: Differences found (see above).")
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
