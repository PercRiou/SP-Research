"""Find timeslot IDs by day/start/end.

Examples:
  python backend/tools/find_timeslot.py --day Thursday --start 10:30:00 --end 12:00:00

Connects to the Docker-published MySQL port (default 3307) unless overridden.
"""

from __future__ import annotations

import argparse
import json

import pymysql


def main() -> int:
    parser = argparse.ArgumentParser(description="Find timeslots by day/start/end")
    parser.add_argument("--day", required=True)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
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
            cur.execute(
                """
                SELECT timeslot_id, day_of_week,
                       TIME_FORMAT(start_time,'%%H:%%i:%%s') AS start_time,
                       TIME_FORMAT(end_time,'%%H:%%i:%%s') AS end_time,
                       duration_hours
                FROM timeslots
                WHERE day_of_week=%s
                  AND TIME_FORMAT(start_time,'%%H:%%i:%%s')=%s
                  AND TIME_FORMAT(end_time,'%%H:%%i:%%s')=%s
                ORDER BY timeslot_id
                """,
                (str(args.day), str(args.start), str(args.end)),
            )
            rows = cur.fetchall()

        print(json.dumps({"query": {"day": args.day, "start": args.start, "end": args.end}, "matches": rows}, indent=2, ensure_ascii=False, default=str))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
