"""Audit Timeslot Data.csv vs final_seed_snapshot.json.

This does NOT modify any files.

It reports:
- How many unique (day,start,end) timeslots exist in the CSV
- How many timeslots exist in the seed snapshot
- Which CSV timeslots are NOT in the seed, split into:
    - excluded by forbidden-window rule (fully within MW 16:30-18:00, Fri 15:00-18:00)
  - missing (not in seed, not excluded)

Run (from repo root SP-Research/):
  python scripts/audit_timeslots_csv_vs_seed.py

Optional:
  python scripts/audit_timeslots_csv_vs_seed.py --csv "../Timeslot Data.csv"
  python scripts/audit_timeslots_csv_vs_seed.py --seed backend/seed_data/final_seed_snapshot.json
"""

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path
from typing import Any, Iterable


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SEED_JSON = REPO_ROOT / "backend" / "seed_data" / "final_seed_snapshot.json"


def _find_default_csv() -> Path:
    candidates = [
        REPO_ROOT.parent / "Timeslot Data.csv",
        REPO_ROOT / "Timeslot Data.csv",
        REPO_ROOT.parent / "Timeslot data.csv",
        REPO_ROOT / "Timeslot data.csv",
    ]
    for p in candidates:
        if p.exists():
            return p
    raise FileNotFoundError(
        "Could not find Timeslot Data.csv. Tried: " + ", ".join(str(p) for p in candidates)
    )


def _parse_time(s: str) -> time:
    raw = (s or "").strip()
    if not raw:
        raise ValueError("Empty time")
    raw = " ".join(raw.split())
    for fmt in ("%H:%M:%S", "%H:%M", "%I:%M %p", "%I %p", "%I:%M%p", "%I%p"):
        try:
            return datetime.strptime(raw.upper(), fmt).time()
        except ValueError:
            pass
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

    low = d.lower()
    aliases = {
        "mon": "Monday",
        "tue": "Tuesday",
        "tues": "Tuesday",
        "wed": "Wednesday",
        "thu": "Thursday",
        "thur": "Thursday",
        "thurs": "Thursday",
        "fri": "Friday",
        "sat": "Saturday",
        "sun": "Sunday",
    }
    if low in aliases:
        return aliases[low]

    t = d.title()
    if t in DAY_ORDER:
        return t

    raise ValueError(f"Unrecognized day: {day!r}")


@dataclass(frozen=True)
class TimeslotKey:
    day_of_week: str
    start_time: str
    end_time: str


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


def _read_csv_keys(csv_path: Path) -> tuple[set[TimeslotKey], int]:
    keys: set[TimeslotKey] = set()
    invalid = 0
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                day = _normalize_day(row.get("Day") or row.get("day") or "")
                st_raw = row.get("Time Start") or row.get("time start") or row.get("Start") or ""
                et_raw = row.get("Time End") or row.get("time end") or row.get("End") or ""
                st = _parse_time(str(st_raw))
                et = _parse_time(str(et_raw))
                if et <= st:
                    raise ValueError("End time must be after start time")
                keys.add(TimeslotKey(day, _time_to_str(st), _time_to_str(et)))
            except Exception:
                invalid += 1
                continue
    return keys, invalid


def _sorted(keys: Iterable[TimeslotKey]) -> list[TimeslotKey]:
    return sorted(keys, key=lambda k: (DAY_ORDER.get(k.day_of_week, 99), k.start_time, k.end_time))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=Path, default=DEFAULT_SEED_JSON)
    parser.add_argument("--csv", type=Path, default=None)
    parser.add_argument("--show", type=int, default=30, help="How many examples to print per bucket")
    args = parser.parse_args(argv)

    seed_path: Path = args.seed
    csv_path: Path = args.csv or _find_default_csv()

    seed = _load_json(seed_path)
    timeslots = seed.get("timeslots")
    if not isinstance(timeslots, list):
        raise TypeError("snapshot['timeslots'] is not a list")

    seed_keys: set[TimeslotKey] = set()
    for ts in timeslots:
        if isinstance(ts, dict):
            k = _ts_key(ts)
            if k:
                seed_keys.add(k)

    csv_keys, invalid = _read_csv_keys(csv_path)

    missing = []
    forbidden = []
    for k in csv_keys:
        if k in seed_keys:
            continue
        if k.day_of_week in FORBIDDEN_WINDOWS:
            fs, fe = FORBIDDEN_WINDOWS[k.day_of_week]
            st = _parse_time(k.start_time)
            et = _parse_time(k.end_time)
            if _contained_in(st, et, fs, fe):
                forbidden.append(k)
                continue
        missing.append(k)

    needle = TimeslotKey("Monday", "17:30:00", "20:30:00")
    if needle in csv_keys:
        fs, fe = FORBIDDEN_WINDOWS["Monday"]
        overlaps_forbidden = _contained_in(time(17, 30), time(20, 30), fs, fe)
    else:
        overlaps_forbidden = False

    print(f"Seed timeslots: {len(seed_keys)}")
    print(f"CSV unique keys: {len(csv_keys)} (invalid rows ignored: {invalid})")
    print(f"CSV keys NOT in seed: {len(missing) + len(forbidden)}")
    print(f"  - excluded by forbidden windows: {len(forbidden)}")
    print(f"  - missing (not excluded): {len(missing)}")
    print()
    print(
        "Check Monday 17:30-20:30: "
        f"in_csv={needle in csv_keys}, in_seed={needle in seed_keys}, contained_in_MW_forbidden={overlaps_forbidden}"
    )

    show = max(0, int(args.show))
    if show:
        print() 
        print(f"Examples missing (first {show}):")
        for k in _sorted(missing)[:show]:
            print(f"  {k.day_of_week} {k.start_time}-{k.end_time}")
        print()
        print(f"Examples excluded by forbidden windows (first {show}):")
        for k in _sorted(forbidden)[:show]:
            print(f"  {k.day_of_week} {k.start_time}-{k.end_time}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
