"""Inspect a section's schedule (from generated_schedules) for a given solver run.

Examples:
  python backend/tools/inspect_section_schedule.py 15 --section CPE4 --day Thursday

Connects to the Docker-published MySQL port (default 3307) unless overridden.
"""

from __future__ import annotations

import argparse
import json

import pymysql


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect generated_schedules rows for a section/day")
    parser.add_argument("run_id", type=int)
    parser.add_argument("--section", required=True)
    parser.add_argument("--day", required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3307)
    parser.add_argument("--user", default="root")
    parser.add_argument("--password", default="password")
    parser.add_argument("--db", default="scheduling_system")
    args = parser.parse_args()

    section = str(args.section or "").strip().upper()
    day = str(args.day or "").strip()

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
                SELECT
                  gs.schedule_id,
                  gs.offering_id,
                  UPPER(COALESCE(co.section_id,'')) AS offering_section_id,
                  UPPER(COALESCE(gs.section_id_snapshot,'')) AS snapshot_section_id,
                  gs.professor_id_snapshot,
                  co.professor_id,
                  gs.day_of_week,
                  TIME_FORMAT(gs.start_time, '%%H:%%i:%%s') AS start_time,
                  TIME_FORMAT(gs.end_time, '%%H:%%i:%%s') AS end_time,
                  gs.meeting_type,
                  gs.timeslot_id,
                  c.course_code AS course_code_db,
                  gs.course_code_snapshot AS course_code_snapshot,
                  gs.course_name_snapshot AS course_name_snapshot
                FROM generated_schedules gs
                JOIN course_offerings co ON co.offering_id = gs.offering_id
                JOIN courses c ON c.course_id = co.course_id
                WHERE gs.solver_run_id=%s
                  AND UPPER(COALESCE(gs.section_id_snapshot,''))=%s
                  AND gs.day_of_week=%s
                ORDER BY gs.start_time, gs.end_time, gs.schedule_id
                """,
                (int(args.run_id), section, day),
            )
            rows = cur.fetchall()

        print(json.dumps({"run_id": args.run_id, "section": section, "day": day, "rows": rows}, indent=2, ensure_ascii=False))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
