"""Rewrite a seed snapshot to use cleaned_timeslot_data_v2.csv.

This updates snapshot['timeslots'] from the cleaned CSV and removes any
timeslot-based references that no longer resolve against the cleaned grid.

Currently cleaned references are applied to:
- professor_timeslots
- course_timeslots
- course_offerings.locked_lecture_timeslot
- course_offerings.locked_lab_timeslot

Run from repo root:
  python backend/tools/update_seed_timeslots_from_cleaned_csv.py
  python backend/tools/update_seed_timeslots_from_cleaned_csv.py --seed backend/seed_data/final_seed_snapshot.json
"""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SEED_PATH = REPO_ROOT / "backend" / "seed_data" / "final_seed_snapshot.json"
DEFAULT_CLEANED_CSV = REPO_ROOT / "cpe_ece_department" / "cleaned_timeslot_data_v2.csv"


def _load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _dump_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def _time_hhmmss(value: str) -> str:
    return datetime.strptime(str(value).strip(), "%H:%M").strftime("%H:%M:%S")


def _timeslot_key(ts: dict[str, Any] | None) -> tuple[str, str, str] | None:
    if not ts:
        return None
    day = str(ts.get("day_of_week") or "").strip()
    start = str(ts.get("start_time") or "").strip()
    end = str(ts.get("end_time") or "").strip()
    if not (day and start and end):
        return None
    return (day, start, end)


def _load_cleaned_timeslots(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for raw in reader:
            day = str(raw.get("Day") or "").strip()
            if not day:
                continue
            start = _time_hhmmss(str(raw.get("Time Start") or "").strip())
            end = _time_hhmmss(str(raw.get("Time End") or "").strip())
            duration = float(str(raw.get("Duration") or "0").strip() or 0)
            notes = str(raw.get("Notes:") or "").strip() or None
            rows.append(
                {
                    "day_of_week": day,
                    "start_time": start,
                    "end_time": end,
                    "duration_hours": duration,
                    "is_blocked": False,
                    "notes": notes,
                }
            )
    rows.sort(key=lambda item: (item["day_of_week"], item["start_time"], item["end_time"]))
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="Rewrite seed snapshot timeslots from cleaned CSV")
    parser.add_argument("--seed", default=str(DEFAULT_SEED_PATH), help="Path to seed snapshot JSON")
    parser.add_argument("--csv", default=str(DEFAULT_CLEANED_CSV), help="Path to cleaned timeslot CSV")
    args = parser.parse_args()

    seed_path = Path(args.seed).resolve()
    cleaned_csv_path = Path(args.csv).resolve()

    snapshot = _load_json(seed_path)
    cleaned_timeslots = _load_cleaned_timeslots(cleaned_csv_path)
    cleaned_keys = {_timeslot_key(ts) for ts in cleaned_timeslots}
    cleaned_keys.discard(None)

    original_timeslots = len(snapshot.get("timeslots", []))
    original_professor_timeslots = len(snapshot.get("professor_timeslots", []))
    original_course_timeslots = len(snapshot.get("course_timeslots", []))

    snapshot["timeslots"] = cleaned_timeslots

    snapshot["professor_timeslots"] = [
        pt
        for pt in snapshot.get("professor_timeslots", [])
        if _timeslot_key(pt.get("timeslot")) in cleaned_keys
    ]

    snapshot["course_timeslots"] = [
        ct
        for ct in snapshot.get("course_timeslots", [])
        if _timeslot_key(ct.get("timeslot")) in cleaned_keys
    ]

    for offering in snapshot.get("course_offerings", []):
        lecture_ts = offering.get("locked_lecture_timeslot")
        if _timeslot_key(lecture_ts) not in cleaned_keys:
            offering["locked_lecture_timeslot"] = None

        lab_ts = offering.get("locked_lab_timeslot")
        if _timeslot_key(lab_ts) not in cleaned_keys:
            offering["locked_lab_timeslot"] = None

    meta = snapshot.setdefault("meta", {})
    meta["cleaned_timeslot_source"] = str(cleaned_csv_path.relative_to(REPO_ROOT).as_posix())
    meta["cleaned_timeslot_count"] = len(cleaned_timeslots)

    _dump_json(seed_path, snapshot)

    print(f"timeslots: {original_timeslots} -> {len(snapshot['timeslots'])}")
    print(f"professor_timeslots: {original_professor_timeslots} -> {len(snapshot['professor_timeslots'])}")
    print(f"course_timeslots: {original_course_timeslots} -> {len(snapshot['course_timeslots'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())