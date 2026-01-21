"""Check whether two timeslot IDs are adjacent (end == start on same day).

Examples:
  python backend/tools/check_adj.py 86 89

Connects to the Docker-published MySQL port (default 3307) unless overridden.
"""

from __future__ import annotations

import argparse
import json

import pymysql


def main() -> int:
    parser = argparse.ArgumentParser(description="Check timeslot adjacency")
    parser.add_argument("a", type=int)
    parser.add_argument("b", type=int)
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
                       TIME_FORMAT(end_time,'%%H:%%i:%%s') AS end_time
                FROM timeslots
                WHERE timeslot_id IN (%s,%s)
                """,
                (int(args.a), int(args.b)),
            )
            rows = {int(r["timeslot_id"]): r for r in cur.fetchall()}

        ta = rows.get(int(args.a))
        tb = rows.get(int(args.b))
        ok = False
        if ta and tb:
            ok = (str(ta["day_of_week"]) == str(tb["day_of_week"])) and (str(ta["end_time"]) == str(tb["start_time"]))

        print(json.dumps({"a": ta, "b": tb, "adjacent": ok}, indent=2, ensure_ascii=False, default=str))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
