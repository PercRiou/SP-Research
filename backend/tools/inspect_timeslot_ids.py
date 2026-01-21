"""Print timeslot rows for given timeslot IDs.

Examples:
  python backend/tools/inspect_timeslot_ids.py 83 89 92

Connects to the Docker-published MySQL port (default 3307) unless overridden.
"""

from __future__ import annotations

import argparse
import json

import pymysql


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect timeslots by id")
    parser.add_argument("ids", nargs="+", type=int)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3307)
    parser.add_argument("--user", default="root")
    parser.add_argument("--password", default="password")
    parser.add_argument("--db", default="scheduling_system")
    args = parser.parse_args()

    conn = pymysql.connect(
        host=args.host,
        port=args.port,
        user=args.user,
        password=args.password,
        database=args.db,
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
    )

    try:
        with conn.cursor() as cur:
            placeholders = ",".join(["%s"] * len(args.ids))
            cur.execute(
                f"""
                SELECT timeslot_id, day_of_week,
                       TIME_FORMAT(start_time,'%%H:%%i:%%s') AS start_time,
                       TIME_FORMAT(end_time,'%%H:%%i:%%s') AS end_time,
                       duration_hours, is_blocked
                FROM timeslots
                WHERE timeslot_id IN ({placeholders})
                ORDER BY day_of_week, start_time, end_time, timeslot_id
                """,
                tuple(int(i) for i in args.ids),
            )
            rows = cur.fetchall()

        print(json.dumps({"ids": args.ids, "timeslots": rows}, indent=2, ensure_ascii=False, default=str))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
