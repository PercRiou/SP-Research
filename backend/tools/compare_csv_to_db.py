"""Compare curriculum CSV contents to seeded DB offerings.

Useful for validating that seeding matches the CSV exactly, especially:
- missing courses
- extra courses
- courses mapped to wrong semester

Runs against the configured DB env vars (same as backend).

Usage (repo root, inside container or locally with correct DB env):
    python backend/tools/compare_csv_to_db.py --academic-year 2025 --section-id A
"""

from __future__ import annotations

import argparse
import csv
import io
import sys
from collections import Counter
from pathlib import Path


# Ensure `import app` works when executed as `python backend/tools/....py`.
_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))


def _decode_csv_bytes(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", errors="replace")


def _iter_csv_rows_with_raw_semester(path: Path):
    text = _decode_csv_bytes(path.read_bytes())
    reader = csv.DictReader(io.StringIO(text, newline=""))
    for raw in reader:
        course_code = (raw.get("Course Code") or "").strip().upper()
        course_name = " ".join(str(raw.get("Course Name") or "").split())
        if not course_code or not course_name:
            continue
        semester_raw = str(raw.get("Semester") or "").strip()
        yield course_code, course_name, semester_raw


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--csv-dir",
        default=None,
        help="CSV folder (default: repo_root/cpe_ece_department or /app/cpe_ece_department in container)",
    )
    parser.add_argument("--academic-year", type=int, default=2025)
    parser.add_argument("--section-id", default="A")
    parser.add_argument("--limit", type=int, default=50, help="Max mismatches to print")
    args = parser.parse_args(argv)

    # Import after argparse so this script can be inspected without DB deps.
    from app.database import SessionLocal
    from app import models
    from sqlalchemy import and_, select

    from seed_from_csv import _parse_semester

    repo_root = Path(__file__).resolve().parents[2]
    default_csv_dir = Path("/app/cpe_ece_department") if Path("/app/cpe_ece_department").exists() else (repo_root / "cpe_ece_department")
    csv_dir = Path(args.csv_dir) if args.csv_dir else default_csv_dir

    files = [("CPE", csv_dir / "CPE DATA.csv"), ("ECE", csv_dir / "ECE DATA.csv")]

    expected: set[tuple[str, str, str, int]] = set()
    sem_raw_counts: Counter[str] = Counter()
    csv_row_keys: Counter[tuple[str, str, str, int]] = Counter()
    csv_rows_total = 0
    for dept_id, path in files:
        if not path.exists():
            raise SystemExit(f"Missing CSV: {path}")
        for code, name, sem_raw in _iter_csv_rows_with_raw_semester(path):
            csv_rows_total += 1
            sem_raw_counts[sem_raw] += 1
            key = (dept_id, code, name, int(_parse_semester(sem_raw)))
            csv_row_keys[key] += 1
            expected.add(key)

    with SessionLocal() as db:
        rows = db.execute(
            select(
                models.CourseOffering.department_id,
                models.Course.course_code,
                models.Course.course_name,
                models.CourseOffering.semester,
            )
            .join(models.Course, models.Course.course_id == models.CourseOffering.course_id)
            .where(
                and_(
                    models.CourseOffering.academic_year == int(args.academic_year),
                    models.CourseOffering.section_id == str(args.section_id),
                )
            )
        ).all()
        actual = {
            (d, (c or "").strip().upper(), " ".join(str(n or "").split()), int(s))
            for (d, c, n, s) in rows
        }

    missing = sorted(expected - actual)
    extra = sorted(actual - expected)

    print("csv_rows_total_nonempty", csv_rows_total)
    print("csv_expected_offerings_unique", len(expected))
    print("db_actual_offerings", len(actual))
    print("missing", len(missing))
    print("extra", len(extra))

    dups = [(k, n) for (k, n) in csv_row_keys.items() if n > 1]
    dups.sort(key=lambda x: (-x[1], x[0]))
    print("csv_duplicate_keys", len(dups))
    if dups:
        print("csv_duplicate_sample", dups[: min(len(dups), int(args.limit))])

    print("distinct_semester_raw", len(sem_raw_counts))
    for sem_raw, count in sem_raw_counts.most_common(20):
        print(repr(sem_raw), count, "->", _parse_semester(sem_raw))

    if missing:
        print("missing_sample", missing[: int(args.limit)])
    if extra:
        print("extra_sample", extra[: int(args.limit)])

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
