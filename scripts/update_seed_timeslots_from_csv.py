"""Sync final_seed_snapshot.json timeslots from a CSV source.

Modes
- Default mode appends only missing timeslots from the CSV.
- --replace mode fully replaces snapshot['timeslots'] using the CSV rows.

Append guarantees
- Does NOT remove or modify any existing snapshot rows.
- Only appends new entries when the (day_of_week, start_time, end_time) key
    does not already exist.
- Skips adding timeslots that are fully within the blocked activity windows
        (i.e., both start_time and end_time fall within the window):
        - Monday & Wednesday: 16:30-18:00
        - Friday:            15:00-18:00

        IMPORTANT: We only skip *new* timeslots when BOTH their start time AND end
        time fall within the window (i.e., fully contained). Evening timeslots that
        merely overlap the window (e.g., 17:30-20:30) are allowed.

Replace guarantees
- Rebuilds snapshot['timeslots'] from the CSV row set.
- Preserves CSV order.
- Copies Notes/Notes: into the seed timeslot notes field.

Run (from repo root: SP-Research/):
    python scripts/update_seed_timeslots_from_csv.py
    python scripts/update_seed_timeslots_from_csv.py --replace --csv cpe_ece_department/cleaned_timeslot_data_v2.csv

Optional:
    python scripts/update_seed_timeslots_from_csv.py --csv "../Timeslot Data.csv"
    python scripts/update_seed_timeslots_from_csv.py --seed backend/seed_data/final_seed_snapshot.json
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SEED_JSON = REPO_ROOT / "backend" / "seed_data" / "final_seed_snapshot.json"


def _find_default_csv() -> Path:
    candidates = [
        # Current canonical cleaned CSV in this repo
        REPO_ROOT / "cpe_ece_department" / "cleaned_timeslot_data_v2.csv",
        # Workspace root (one level above repo root in this workspace)
        REPO_ROOT.parent / "Timeslot Data.csv",
        # Repo root
        REPO_ROOT / "Timeslot Data.csv",
        # Common alternates
        REPO_ROOT.parent / "Timeslot data.csv",
        REPO_ROOT / "Timeslot data.csv",
    ]
    for p in candidates:
        if p.exists():
            return p
    raise FileNotFoundError(
        "Could not find Timeslot Data.csv. Tried: "
        + ", ".join(str(p) for p in candidates)
        + ". Use --csv to specify the path."
    )


def _parse_time(s: str) -> time:
    raw = (s or "").strip()
    if not raw:
        raise ValueError("Empty time")

    # Normalize whitespace
    raw = " ".join(raw.split())

    # Try common formats in order.
    for fmt in ("%H:%M:%S", "%H:%M", "%I:%M %p", "%I %p", "%I:%M%p", "%I%p"):
        try:
            return datetime.strptime(raw.upper(), fmt).time()
        except ValueError:
            pass

    # Allow plain hour like "18"
    try:
        h = int(raw)
        if 0 <= h <= 23:
            return time(hour=h, minute=0, second=0)
    except ValueError:
        pass

    raise ValueError(f"Unrecognized time format: {s!r}")


def _time_to_str(t: time) -> str:
    return t.strftime("%H:%M:%S")


def _contained_in(a_start: time, a_end: time, b_start: time, b_end: time) -> bool:
    # True when [a_start, a_end] is fully inside [b_start, b_end]
    return a_start >= b_start and a_end <= b_end


@dataclass(frozen=True)
class TimeslotKey:
    day_of_week: str
    start_time: str
    end_time: str


DAY_ORDER = {
    "Monday": 1,
    "Tuesday": 2,
    "Wednesday": 3,
    "Thursday": 4,
    "Friday": 5,
    "Saturday": 6,
    "Sunday": 7,
}


FORBIDDEN_WINDOWS: dict[str, tuple[time, time]] = {
    "Monday": (time(16, 30), time(18, 0)),
    "Wednesday": (time(16, 30), time(18, 0)),
    "Friday": (time(15, 0), time(18, 0)),
}


def _normalize_day(day: str) -> str:
    d = (day or "").strip()
    if not d:
        raise ValueError("Empty day")
    # Keep canonical title-case days used by the snapshot.
    d = d.capitalize()
    # Handle common variations
    if d.lower() in {"thu", "thur", "thurs"}:
        return "Thursday"
    if d.lower() in {"tue", "tues"}:
        return "Tuesday"
    if d.lower() in {"wed"}:
        return "Wednesday"
    if d.lower() in {"sat"}:
        return "Saturday"
    if d.lower() in {"sun"}:
        return "Sunday"
    if d.lower() in {"mon"}:
        return "Monday"
    if d.lower() in {"fri"}:
        return "Friday"

    # If already canonical (Monday, Tuesday, ...), keep it.
    if d in DAY_ORDER:
        return d

    # Try Title() as last resort.
    d2 = d.title()
    if d2 in DAY_ORDER:
        return d2

    raise ValueError(f"Unrecognized day: {day!r}")


def _ts_key(ts: dict[str, Any]) -> TimeslotKey | None:
    day = str(ts.get("day_of_week") or "").strip()
    st = str(ts.get("start_time") or "").strip()
    et = str(ts.get("end_time") or "").strip()
    if not (day and st and et):
        return None
    return TimeslotKey(day_of_week=day, start_time=st, end_time=et)


def _load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _dump_json(path: Path, payload: dict[str, Any]) -> None:
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
        f.write("\n")


def merge_timeslots_from_csv(*, seed: dict[str, Any], csv_path: Path) -> dict[str, int]:
    timeslots = seed.get("timeslots")
    if not isinstance(timeslots, list):
        raise TypeError("snapshot['timeslots'] is not a list")

    existing_keys: set[TimeslotKey] = set()
    for ts in timeslots:
        if not isinstance(ts, dict):
            continue
        k = _ts_key(ts)
        if k:
            existing_keys.add(k)

    added: list[dict[str, Any]] = []
    skipped_existing = 0
    skipped_forbidden = 0
    skipped_invalid = 0

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                day = _normalize_day(row.get("Day") or row.get("day") or "")
                duration_raw = (row.get("Duration") or row.get("duration") or "").strip()
                start_raw = row.get("Time Start") or row.get("time start") or row.get("Start") or ""
                end_raw = row.get("Time End") or row.get("time end") or row.get("End") or ""

                start_t = _parse_time(str(start_raw))
                end_t = _parse_time(str(end_raw))
                if end_t <= start_t:
                    raise ValueError(f"End time must be after start time ({start_raw} -> {end_raw})")

                try:
                    duration_hours = float(duration_raw)
                except ValueError:
                    # If duration is blank or invalid, compute from start/end
                    minutes = (end_t.hour * 60 + end_t.minute) - (start_t.hour * 60 + start_t.minute)
                    duration_hours = minutes / 60.0

                # Enforce forbidden windows for *new* additions only.
                # Rule: only skip when BOTH start and end are inside the window.
                if day in FORBIDDEN_WINDOWS:
                    fs, fe = FORBIDDEN_WINDOWS[day]
                    if _contained_in(start_t, end_t, fs, fe):
                        skipped_forbidden += 1
                        continue

                start_s = _time_to_str(start_t)
                end_s = _time_to_str(end_t)
                key = TimeslotKey(day_of_week=day, start_time=start_s, end_time=end_s)
                if key in existing_keys:
                    skipped_existing += 1
                    continue

                ts_obj = {
                    "day_of_week": day,
                    "start_time": start_s,
                    "end_time": end_s,
                    "duration_hours": float(duration_hours),
                    "is_blocked": False,
                    "notes": None,
                }
                added.append(ts_obj)
                existing_keys.add(key)
            except Exception:
                skipped_invalid += 1
                continue

    # Deterministic append order (keeps existing list untouched).
    added.sort(key=lambda ts: (DAY_ORDER.get(str(ts.get("day_of_week")), 99), str(ts.get("start_time")), str(ts.get("end_time"))))

    if added:
        timeslots.extend(added)
        seed["timeslots"] = timeslots

    return {
        "added": len(added),
        "skipped_existing": skipped_existing,
        "skipped_forbidden": skipped_forbidden,
        "skipped_invalid": skipped_invalid,
        "total_after": len(timeslots),
    }


def replace_timeslots_from_csv(*, seed: dict[str, Any], csv_path: Path) -> dict[str, int]:
    timeslots = seed.get("timeslots")
    if not isinstance(timeslots, list):
        raise TypeError("snapshot['timeslots'] is not a list")

    replacement: list[dict[str, Any]] = []
    seen_keys: set[TimeslotKey] = set()
    skipped_invalid = 0
    skipped_duplicates = 0

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                day = _normalize_day(row.get("Day") or row.get("day") or "")
                duration_raw = (row.get("Duration") or row.get("duration") or "").strip()
                start_raw = row.get("Time Start") or row.get("time start") or row.get("Start") or ""
                end_raw = row.get("Time End") or row.get("time end") or row.get("End") or ""
                notes_raw = (
                    row.get("Notes:")
                    or row.get("Notes")
                    or row.get("notes")
                    or ""
                )

                start_t = _parse_time(str(start_raw))
                end_t = _parse_time(str(end_raw))
                if end_t <= start_t:
                    raise ValueError(f"End time must be after start time ({start_raw} -> {end_raw})")

                try:
                    duration_hours = float(duration_raw)
                except ValueError:
                    minutes = (end_t.hour * 60 + end_t.minute) - (start_t.hour * 60 + start_t.minute)
                    duration_hours = minutes / 60.0

                start_s = _time_to_str(start_t)
                end_s = _time_to_str(end_t)
                key = TimeslotKey(day_of_week=day, start_time=start_s, end_time=end_s)
                if key in seen_keys:
                    skipped_duplicates += 1
                    continue

                replacement.append(
                    {
                        "day_of_week": day,
                        "start_time": start_s,
                        "end_time": end_s,
                        "duration_hours": float(duration_hours),
                        "is_blocked": False,
                        "notes": str(notes_raw).strip() or None,
                    }
                )
                seen_keys.add(key)
            except Exception:
                skipped_invalid += 1
                continue

    seed["timeslots"] = replacement
    return {
        "replaced_from": len(timeslots),
        "replaced_to": len(replacement),
        "skipped_invalid": skipped_invalid,
        "skipped_duplicates": skipped_duplicates,
        "total_after": len(replacement),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=Path, default=DEFAULT_SEED_JSON)
    parser.add_argument("--csv", type=Path, default=None)
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Replace snapshot['timeslots'] from the CSV instead of append-only sync",
    )
    args = parser.parse_args(argv)

    seed_path: Path = args.seed
    csv_path: Path = args.csv or _find_default_csv()

    if not seed_path.exists():
        print(f"Seed file not found: {seed_path}")
        return 2
    if not csv_path.exists():
        print(f"CSV file not found: {csv_path}")
        return 2

    backup = seed_path.with_suffix(".json.bak-timeslot-update")
    if backup.exists():
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        backup = seed_path.with_suffix(f".json.bak-timeslot-update-{stamp}")
    shutil.copy2(seed_path, backup)
    print(f"Backup written to: {backup}")

    seed = _load_json(seed_path)
    if args.replace:
        stats = replace_timeslots_from_csv(seed=seed, csv_path=csv_path)
        _dump_json(seed_path, seed)
        print(
            "Replaced timeslots:\n"
            f"  replaced_from={stats['replaced_from']}\n"
            f"  replaced_to={stats['replaced_to']}\n"
            f"  skipped_invalid={stats['skipped_invalid']}\n"
            f"  skipped_duplicates={stats['skipped_duplicates']}\n"
            f"  total_after={stats['total_after']}\n"
            f"CSV used: {csv_path}"
        )
        return 0

    stats = merge_timeslots_from_csv(seed=seed, csv_path=csv_path)

    if stats["added"] == 0:
        print("No new timeslots to add (seed already covers all non-forbidden CSV rows).")
        return 0

    _dump_json(seed_path, seed)

    print(
        "Added timeslots:\n"
        f"  added={stats['added']}\n"
        f"  skipped_existing={stats['skipped_existing']}\n"
        f"  skipped_forbidden={stats['skipped_forbidden']}\n"
        f"  skipped_invalid={stats['skipped_invalid']}\n"
        f"  total_after={stats['total_after']}\n"
        f"CSV used: {csv_path}"
    )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
