"""Update final_seed_snapshot.json to clear course_timeslots without touching the DB.
Run from repo root with the venv Python.
"""
from pathlib import Path
import json
from datetime import datetime, timezone

seed_path = Path("backend") / "seed_data" / "final_seed_snapshot.json"
if not seed_path.exists():
    print(f"Seed file not found: {seed_path}")
    raise SystemExit(1)

with seed_path.open("r", encoding="utf-8") as f:
    data = json.load(f)

old_count = len(data.get("course_timeslots", []))
if old_count == 0:
    print("Seed snapshot already has 0 course_timeslots.")
else:
    data["course_timeslots"] = []
    data.setdefault("meta", {})["exported_at"] = datetime.now(timezone.utc).isoformat()
    with seed_path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    print(f"Cleared {old_count} course_timeslots in {seed_path}")
