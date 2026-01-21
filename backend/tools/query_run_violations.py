"""Query schedule_violations for a given solver_run_id.

Examples:
  python backend/tools/query_run_violations.py 10
  python backend/tools/query_run_violations.py 10 --rules HC7 HC8 --limit 30

Connects to the Docker-published MySQL port (default 3307) unless overridden.
"""

from __future__ import annotations

import argparse
import json

import pymysql


def main() -> int:
    parser = argparse.ArgumentParser(description="Query schedule_violations by solver_run_id")
    parser.add_argument("run_id", type=int)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3307)
    parser.add_argument("--user", default="root")
    parser.add_argument("--password", default="password")
    parser.add_argument("--db", default="scheduling_system")
    parser.add_argument("--rules", nargs="*", default=None, help="Optional rule codes to sample (e.g. HC7 HC8)")
    parser.add_argument("--limit", type=int, default=20)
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
                SELECT meeting_type, COUNT(*) AS c
                FROM generated_schedules
                WHERE solver_run_id=%s
                GROUP BY meeting_type
                ORDER BY meeting_type
                """,
                (int(args.run_id),),
            )
            schedule_counts_by_type = cur.fetchall()

            cur.execute(
                """
                SELECT day_of_week, COUNT(*) AS c
                FROM generated_schedules
                WHERE solver_run_id=%s
                GROUP BY day_of_week
                ORDER BY FIELD(day_of_week,'Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday')
                """,
                (int(args.run_id),),
            )
            schedule_counts_by_day = cur.fetchall()

            cur.execute(
                """
                SELECT vr.rule_code, COUNT(*) AS c
                FROM schedule_violations sv
                JOIN generated_schedules gs ON gs.schedule_id = sv.schedule_id
                JOIN violation_rules vr ON vr.rule_id = sv.rule_id
                WHERE gs.solver_run_id=%s
                GROUP BY vr.rule_code
                ORDER BY c DESC, vr.rule_code
                """,
                (int(args.run_id),),
            )
            counts = cur.fetchall()

            sample = []
            rule_meta = []
            if args.rules:
                placeholders = ",".join(["%s"] * len(args.rules))

                cur.execute(
                    f"""
                    SELECT rule_code, enabled, constraint_type, penalty_points
                    FROM violation_rules
                    WHERE rule_code IN ({placeholders})
                    ORDER BY rule_code
                    """,
                    tuple(args.rules),
                )
                rule_meta = cur.fetchall()

                sql = f"""
                    SELECT vr.rule_code, sv.violation_details
                    FROM schedule_violations sv
                    JOIN generated_schedules gs ON gs.schedule_id = sv.schedule_id
                    JOIN violation_rules vr ON vr.rule_id = sv.rule_id
                    WHERE gs.solver_run_id=%s AND vr.rule_code IN ({placeholders})
                    ORDER BY sv.violation_id DESC
                    LIMIT %s
                """
                cur.execute(sql, (int(args.run_id), *args.rules, int(args.limit)))
                sample = cur.fetchall()

        payload = {
            "run_id": args.run_id,
            "schedule_counts_by_type": schedule_counts_by_type,
            "schedule_counts_by_day": schedule_counts_by_day,
            "rule_meta": rule_meta,
            "violation_counts_by_rule": counts,
            "sample": sample,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
