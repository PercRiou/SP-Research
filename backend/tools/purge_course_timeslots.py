"""Purge `course_timeslots` rows from the live DB and update final seed snapshot.

Why this exists:
  When running MySQL via docker-compose, the DB is typically published on host port 3307.
  Local scripts that default to localhost:3306 will fail or hit the wrong database.

Examples:
  # docker-compose default in this repo
  .\.venv\Scripts\python.exe backend\tools\purge_course_timeslots.py

  # override connection info
  .\.venv\Scripts\python.exe backend\tools\purge_course_timeslots.py --host 127.0.0.1 --port 3307 --user root --password password --db scheduling_system
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import pymysql


def purge_db(host: str, port: int, user: str, password: str, db: str) -> None:
    conn = pymysql.connect(host=host, port=port, user=user, password=password, database=db, autocommit=True)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM course_timeslots")
            (count,) = cur.fetchone()
            print(f"Found {count} course_timeslots rows.")
            if count:
                cur.execute("DELETE FROM course_timeslots")
                print(f"Deleted {count} course_timeslots rows.")
            else:
                print("No course_timeslots rows to delete.")
    finally:
        conn.close()


def update_seed_snapshot():
    repo_root = Path(__file__).resolve().parents[2]
    seed_path = repo_root / "backend" / "seed_data" / "final_seed_snapshot.json"
    if not seed_path.exists():
        print(f"Seed file not found: {seed_path}")
        return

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
        print(f"Updated seed snapshot: cleared {old_count} course_timeslots in {seed_path}")


def main():
    parser = argparse.ArgumentParser(description="Purge course_timeslots table and update final seed snapshot")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3307)
    parser.add_argument("--user", default="root")
    parser.add_argument("--password", default="password")
    parser.add_argument("--db", default="scheduling_system")
    args = parser.parse_args()

    purge_db(args.host, args.port, args.user, args.password, args.db)
    update_seed_snapshot()


if __name__ == "__main__":
    main()
