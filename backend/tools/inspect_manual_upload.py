"""Inspect manual schedule uploads and compare them to solver constraints.

This is a lightweight, read-only helper meant for Windows dev setups.
It connects to the Docker-published MySQL port (default 3307) unless overridden.

Examples:
  .\.venv\Scripts\python.exe backend\tools\inspect_manual_upload.py --latest --year 2025 --semester 1
  .\.venv\Scripts\python.exe backend\tools\inspect_manual_upload.py --upload-id 3

Outputs JSON with:
  - upload metadata
  - violations grouped by rule_code/constraint_type
  - completeness check: per-offering lecture/lab total hours vs course lecture_hours/lab_hours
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


def _fetch_one(conn: pymysql.connections.Connection, sql: str, params: tuple[Any, ...]) -> dict[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()


def _fetch_all(conn: pymysql.connections.Connection, sql: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return list(cur.fetchall())


def _get_latest_upload_id(conn: pymysql.connections.Connection, year: int, semester: int) -> int | None:
    row = _fetch_one(
        conn,
        """
        SELECT upload_id
        FROM manual_schedule_uploads
        WHERE academic_year=%s AND semester=%s
        ORDER BY upload_timestamp DESC, upload_id DESC
        LIMIT 1
        """,
        (year, semester),
    )
    if not row:
        return None
    return int(row["upload_id"])


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect manual schedule uploads")
    parser.add_argument("--upload-id", type=int, default=None)
    parser.add_argument("--latest", action="store_true")
    parser.add_argument("--year", type=int, default=None)
    parser.add_argument("--semester", type=int, default=None)

    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3307)
    parser.add_argument("--user", default="root")
    parser.add_argument("--password", default="password")
    parser.add_argument("--db", default="scheduling_system")

    parser.add_argument("--out", default=None)

    args = parser.parse_args()

    cfg = DbConfig(host=args.host, port=args.port, user=args.user, password=args.password, db=args.db)
    conn = _connect(cfg)
    try:
        upload_id = args.upload_id
        if args.latest:
            if args.year is None or args.semester is None:
                raise SystemExit("--latest requires --year and --semester")
            upload_id = _get_latest_upload_id(conn, int(args.year), int(args.semester))

        if not upload_id:
            payload = {
                "upload": None,
                "message": "No manual uploads found for the given filters.",
            }
            out = json.dumps(payload, indent=2)
            if args.out:
                with open(args.out, "w", encoding="utf-8") as f:
                    f.write(out)
                print(json.dumps({"wrote": args.out}))
            else:
                print(out)
            return 0

        upload = _fetch_one(
            conn,
            """
            SELECT upload_id, filename, uploaded_by, upload_timestamp,
                   academic_year, semester, total_entries, total_violations,
                   total_penalty_points, validation_status, error_summary
            FROM manual_schedule_uploads
            WHERE upload_id=%s
            """,
            (int(upload_id),),
        )

        schedule_counts = _fetch_one(
            conn,
            """
            SELECT
              COUNT(*) AS schedule_rows,
              COUNT(DISTINCT offering_id) AS offerings,
              SUM(CASE WHEN meeting_type='lecture' THEN 1 ELSE 0 END) AS lecture_rows,
              SUM(CASE WHEN meeting_type='lab' THEN 1 ELSE 0 END) AS lab_rows
            FROM generated_schedules
            WHERE upload_id=%s
            """,
            (int(upload_id),),
        ) or {}

        violations = _fetch_all(
            conn,
            """
            SELECT vr.constraint_type, vr.rule_code, vr.rule_name, COUNT(*) AS cnt
            FROM schedule_violations sv
            JOIN violation_rules vr ON vr.rule_id = sv.rule_id
            JOIN generated_schedules gs ON gs.schedule_id = sv.schedule_id
            WHERE gs.upload_id=%s
            GROUP BY vr.constraint_type, vr.rule_code, vr.rule_name
            ORDER BY vr.constraint_type DESC, cnt DESC, vr.rule_code ASC
            """,
            (int(upload_id),),
        )

        violation_examples = _fetch_all(
            conn,
            """
            SELECT vr.constraint_type, vr.rule_code, sv.violation_details
            FROM schedule_violations sv
            JOIN violation_rules vr ON vr.rule_id = sv.rule_id
            JOIN generated_schedules gs ON gs.schedule_id = sv.schedule_id
            WHERE gs.upload_id=%s
            ORDER BY sv.violation_id DESC
            LIMIT 20
            """,
            (int(upload_id),),
        )

        # Completeness check: sum scheduled hours per offering + meeting_type vs course lecture_hours/lab_hours.
        # Note: We interpret schedule row duration as end-start in minutes.
        completeness = _fetch_all(
            conn,
            """
            SELECT
              gs.offering_id,
              co.section_id,
              c.course_code,
              c.course_name,
              gs.meeting_type,
              ROUND(SUM(TIMESTAMPDIFF(MINUTE, gs.start_time, gs.end_time)) / 60.0, 2) AS scheduled_hours,
              CASE WHEN gs.meeting_type='lecture' THEN c.lecture_hours ELSE c.lab_hours END AS expected_hours
            FROM generated_schedules gs
            JOIN course_offerings co ON co.offering_id = gs.offering_id
            JOIN courses c ON c.course_id = co.course_id
            WHERE gs.upload_id=%s
            GROUP BY gs.offering_id, co.section_id, c.course_code, c.course_name, gs.meeting_type, c.lecture_hours, c.lab_hours
            ORDER BY ABS(scheduled_hours - expected_hours) DESC, c.course_code ASC
            """,
            (int(upload_id),),
        )

        mismatches: list[dict[str, Any]] = []
        for row in completeness:
            try:
                scheduled = float(row.get("scheduled_hours") or 0.0)
                expected = float(row.get("expected_hours") or 0.0)
            except Exception:
                continue
            if abs(scheduled - expected) > 0.01:
                mismatches.append(row)

        payload = {
            "upload": upload,
            "schedule_counts": schedule_counts,
            "violations_grouped": violations,
            "violation_examples": violation_examples,
            "completeness": {
                "rows": len(completeness),
                "mismatches": len(mismatches),
                "top_mismatches": mismatches[:25],
            },
        }

        out = json.dumps(payload, indent=2, default=str)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(out)
            print(json.dumps({"wrote": args.out}))
        else:
            print(out)
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
