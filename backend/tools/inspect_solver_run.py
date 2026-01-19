"""Inspect solver run state + potential infeasibility drivers.

This is a lightweight, read-only helper meant for Windows dev setups.
It connects to the Docker-published MySQL port (default 3307) unless overridden.

Examples:
  # Default docker-compose defaults
  .\.venv\Scripts\python.exe backend\tools\inspect_solver_run.py 179

  # Override connection info
  .\.venv\Scripts\python.exe backend\tools\inspect_solver_run.py 179 --host 127.0.0.1 --port 3307 --user root --password password --db scheduling_system

Notes:
  - docker-compose.yml maps host 3307 -> container 3306
  - If you run MySQL directly on your machine, you likely want port 3306.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from typing import Any

import pymysql


@dataclass(frozen=True)
class DbConfig:
    host: str
    port: int
    user: str
    password: str
    db: str


def _connect(cfg: DbConfig) -> pymysql.connections.Connection:
    return pymysql.connect(
        host=cfg.host,
        port=cfg.port,
        user=cfg.user,
        password=cfg.password,
        database=cfg.db,
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
    )


def _fetch_one(cur: pymysql.cursors.Cursor, sql: str, args: tuple[Any, ...]) -> dict[str, Any] | None:
    cur.execute(sql, args)
    row = cur.fetchone()
    return dict(row) if row else None


def _fetch_all(cur: pymysql.cursors.Cursor, sql: str, args: tuple[Any, ...]) -> list[dict[str, Any]]:
    cur.execute(sql, args)
    return [dict(r) for r in cur.fetchall()]


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect a solver_run and related constraints data")
    parser.add_argument("run_id", type=int, nargs="?", help="solver_run_id (omit when using --latest)")
    parser.add_argument(
        "--latest",
        action="store_true",
        help="Inspect the latest run for a given --year/--semester (optionally filtered by --solver).",
    )
    parser.add_argument("--year", type=int, default=None, help="Academic year (required with --latest)")
    parser.add_argument("--semester", type=int, default=None, help="Semester (required with --latest)")
    parser.add_argument("--solver", default=None, choices=["lp", "asp"], help="Optional solver_type filter")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3307)
    parser.add_argument("--user", default="root")
    parser.add_argument("--password", default="password")
    parser.add_argument("--db", default="scheduling_system")
    parser.add_argument(
        "--out",
        default=None,
        help="Optional path to write full JSON output (recommended on Windows terminals).",
    )
    args = parser.parse_args()

    if args.latest:
        if args.year is None or args.semester is None:
            raise SystemExit("--latest requires --year and --semester")
    else:
        if args.run_id is None:
            raise SystemExit("run_id is required unless --latest is provided")

    cfg = DbConfig(host=args.host, port=args.port, user=args.user, password=args.password, db=args.db)

    conn = _connect(cfg)
    try:
        with conn.cursor() as cur:
            run_id = args.run_id
            if args.latest:
                row = _fetch_one(
                    cur,
                    """
                    SELECT solver_run_id AS id
                    FROM solver_runs
                    WHERE academic_year=%s AND semester=%s
                      AND (%s IS NULL OR solver_type=%s)
                    ORDER BY solver_run_id DESC
                    LIMIT 1
                    """,
                    (int(args.year), int(args.semester), args.solver, args.solver),
                )
                run_id = int(row["id"]) if row else None

            if run_id is None:
                print({"error": "No solver run found for the given filters"})
                return 2

            run = _fetch_one(
                cur,
                """
                SELECT solver_run_id, academic_year, semester, solver_type, status,
                       total_violations, total_penalty_points, error_message,
                       run_timestamp, solver_time_seconds
                FROM solver_runs
                WHERE solver_run_id=%s
                """,
                (int(run_id),),
            )
            if not run:
                print({"error": f"solver_run_id not found: {run_id}"})
                return 2

            ay = int(run["academic_year"])
            sem = int(run["semester"])

            counts = {}
            counts["timeslots_blocked"] = _fetch_one(
                cur,
                "SELECT COUNT(*) AS c FROM timeslots WHERE is_blocked=1",
                tuple(),
            )["c"]

            ct = _fetch_one(
                cur,
                """
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN is_required=1 THEN 1 ELSE 0 END) AS required
                FROM course_timeslots
                """,
                tuple(),
            )
            counts["course_timeslots_total"] = int(ct["total"] or 0)
            counts["course_timeslots_required"] = int(ct["required"] or 0)

            off = _fetch_one(
                cur,
                """
                SELECT
                  COUNT(*) AS total_offerings,
                  SUM(CASE WHEN professor_id IS NOT NULL THEN 1 ELSE 0 END) AS has_professor,
                  SUM(CASE WHEN is_professor_locked=1 THEN 1 ELSE 0 END) AS professor_locked,
                  SUM(CASE WHEN locked_lecture_timeslot_id IS NOT NULL THEN 1 ELSE 0 END) AS locked_lecture_timeslot,
                  SUM(CASE WHEN locked_lab_timeslot_id IS NOT NULL THEN 1 ELSE 0 END) AS locked_lab_timeslot,
                  SUM(CASE WHEN locked_lecture_room_id IS NOT NULL THEN 1 ELSE 0 END) AS locked_lecture_room,
                  SUM(CASE WHEN locked_lab_room_id IS NOT NULL THEN 1 ELSE 0 END) AS locked_lab_room
                FROM course_offerings
                WHERE academic_year=%s AND semester=%s
                """,
                (ay, sem),
            )
            counts.update({k: int(off[k] or 0) for k in off.keys()})

            ct_term = _fetch_one(
                cur,
                """
                SELECT COUNT(*) AS c
                FROM course_timeslots ct
                JOIN course_offerings co ON co.course_id = ct.course_id
                WHERE co.academic_year=%s AND co.semester=%s
                """,
                (ay, sem),
            )["c"]
            counts["course_timeslots_rows_for_term_courses"] = int(ct_term or 0)

            top_restricted = _fetch_all(
                cur,
                """
                SELECT
                  co.course_id,
                  c.course_code,
                  c.course_name,
                  SUM(CASE WHEN ct.meeting_type='lecture' THEN 1 ELSE 0 END) AS lecture_rows,
                  SUM(CASE WHEN ct.meeting_type='lab' THEN 1 ELSE 0 END) AS lab_rows,
                  SUM(CASE WHEN ct.is_required=1 THEN 1 ELSE 0 END) AS required_rows
                FROM course_timeslots ct
                JOIN course_offerings co ON co.course_id = ct.course_id
                JOIN courses c ON c.course_id = co.course_id
                WHERE co.academic_year=%s AND co.semester=%s
                GROUP BY co.course_id, c.course_code, c.course_name
                ORDER BY required_rows DESC, (lecture_rows + lab_rows) DESC
                LIMIT 25
                """,
                (ay, sem),
            )

        payload = {"solver_run": run, "counts": counts, "top_restricted_term_courses": top_restricted}

        # Compact summary for terminal visibility.
        summary = {
            "solver_run_id": run["solver_run_id"],
            "status": run["status"],
            "academic_year": run["academic_year"],
            "semester": run["semester"],
            "solver_type": run["solver_type"],
            "course_timeslots_total": counts["course_timeslots_total"],
            "course_timeslots_rows_for_term_courses": counts["course_timeslots_rows_for_term_courses"],
            "locked_lecture_timeslot": counts["locked_lecture_timeslot"],
            "locked_lab_timeslot": counts["locked_lab_timeslot"],
            "timeslots_blocked": counts["timeslots_blocked"],
        }
        print(json.dumps({"summary": summary}, indent=2, ensure_ascii=False))

        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2, ensure_ascii=False, default=str)
            print(json.dumps({"wrote": args.out}, indent=2, ensure_ascii=False))

        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
