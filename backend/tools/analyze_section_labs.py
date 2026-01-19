"""Analyze section lab counts to diagnose HC9 pressure.

Usage:
  .\.venv\Scripts\python.exe backend\tools\analyze_section_labs.py --year 2025 --semester 1
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict

import pymysql


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3307)
    parser.add_argument("--user", default="root")
    parser.add_argument("--password", default="password")
    parser.add_argument("--db", default="scheduling_system")
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--semester", type=int, required=True)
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

    with conn.cursor() as cur:
        # Count labs per section
        cur.execute(
            """
            SELECT
              co.section_id,
              COUNT(*) AS lab_count,
              GROUP_CONCAT(c.course_code SEPARATOR ', ') AS labs
            FROM course_offerings co
            JOIN courses c ON c.course_id = co.course_id
            WHERE co.academic_year = %s
              AND co.semester = %s
              AND c.is_lab = 1
            GROUP BY co.section_id
            ORDER BY lab_count DESC
            """,
            (args.year, args.semester),
        )
        section_labs = list(cur.fetchall())

        # Count labs per professor
        cur.execute(
            """
            SELECT
              CONCAT(p.last_name, ', ', p.first_name) AS professor,
              co.professor_id,
              COUNT(*) AS lab_count,
              GROUP_CONCAT(DISTINCT co.section_id SEPARATOR ', ') AS sections,
              GROUP_CONCAT(c.course_code SEPARATOR ', ') AS labs
            FROM course_offerings co
            JOIN courses c ON c.course_id = co.course_id
            JOIN professors p ON p.professor_id = co.professor_id
            WHERE co.academic_year = %s
              AND co.semester = %s
              AND c.is_lab = 1
            GROUP BY co.professor_id, p.last_name, p.first_name
            ORDER BY lab_count DESC
            """,
            (args.year, args.semester),
        )
        prof_labs = list(cur.fetchall())

        # Total offerings summary
        cur.execute(
            """
            SELECT
              SUM(CASE WHEN c.is_lab = 1 THEN 1 ELSE 0 END) AS total_labs,
              SUM(CASE WHEN c.is_lab = 0 THEN 1 ELSE 0 END) AS total_lectures,
              COUNT(*) AS total_offerings
            FROM course_offerings co
            JOIN courses c ON c.course_id = co.course_id
            WHERE co.academic_year = %s AND co.semester = %s
            """,
            (args.year, args.semester),
        )
        summary = cur.fetchone()

    conn.close()

    result = {
        "summary": {k: int(v or 0) for k, v in summary.items()},
        "sections_by_lab_count": section_labs,
        "professors_by_lab_count": prof_labs,
    }

    # Write to file for full inspection
    with open("temp/analyze_section_labs.json", "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False, default=str)

    # Short summary for terminal
    print("=== Lab Analysis Summary ===")
    print(f"Total offerings: {summary['total_offerings']}, Labs: {summary['total_labs']}, Lectures: {summary['total_lectures']}")
    print("\nSections with most labs:")
    for s in section_labs[:10]:
        print(f"  {s['section_id']}: {s['lab_count']} labs")
    print("\nProfessors with most labs:")
    for p in prof_labs[:10]:
        print(f"  {p['professor']}: {p['lab_count']} labs across {p['sections']}")
    print(f"\nFull details written to temp/analyze_section_labs.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
