"""Find lecture→lecture→lab consecutive triplets inside a solver run's generated schedule.

This is a direct DB-level check (independent of validator rule recording).

Examples:
  python backend/tools/find_consecutive_llab.py 10
  python backend/tools/find_consecutive_llab.py 10 --top 50

Connects to the Docker-published MySQL port (default 3307) unless overridden.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, DefaultDict, Iterable

import pymysql


@dataclass(frozen=True)
class Row:
    schedule_id: int
    professor_id: int | None
    professor_name: str | None
    section_id: str | None
    day: str
    start_time: str
    end_time: str
    meeting_type: str
    course_code: str | None
    course_name: str | None


def _is_consecutive(a: Row, b: Row) -> bool:
    return a.end_time == b.start_time


def _iter_triplets(items: list[Row]) -> Iterable[tuple[Row, Row, Row]]:
    for i in range(len(items) - 2):
        yield items[i], items[i + 1], items[i + 2]


def main() -> int:
    parser = argparse.ArgumentParser(description="Find lecture→lecture→lab consecutive triplets")
    parser.add_argument("run_id", type=int)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=3307)
    parser.add_argument("--user", default="root")
    parser.add_argument("--password", default="password")
    parser.add_argument("--db", default="scheduling_system")
    parser.add_argument("--top", type=int, default=25, help="Max examples to print")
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
                SELECT
                  schedule_id,
                  professor_id_snapshot AS professor_id,
                  professor_name_snapshot AS professor_name,
                  section_id_snapshot AS section_id,
                  day_of_week AS day,
                                    TIME_FORMAT(start_time, '%%H:%%i:%%s') AS start_time,
                                    TIME_FORMAT(end_time, '%%H:%%i:%%s') AS end_time,
                  meeting_type,
                  course_code_snapshot AS course_code,
                  course_name_snapshot AS course_name
                FROM generated_schedules
                WHERE solver_run_id=%s
                ORDER BY day_of_week, start_time
                """,
                (int(args.run_id),),
            )
            raw: list[dict[str, Any]] = list(cur.fetchall())

        rows = [Row(**r) for r in raw]

        by_prof_day: DefaultDict[tuple[int, str], list[Row]] = defaultdict(list)
        by_sect_day: DefaultDict[tuple[str, str], list[Row]] = defaultdict(list)

        for r in rows:
            if r.professor_id is not None:
                by_prof_day[(int(r.professor_id), r.day)].append(r)
            if r.section_id:
                by_sect_day[(str(r.section_id), r.day)].append(r)

        def find(grouped: dict[tuple[Any, str], list[Row]]) -> list[tuple[tuple[Any, str], Row, Row, Row]]:
            out: list[tuple[tuple[Any, str], Row, Row, Row]] = []
            for key, items in grouped.items():
                items_sorted = sorted(items, key=lambda x: x.start_time)
                for a, b, c in _iter_triplets(items_sorted):
                    if not (_is_consecutive(a, b) and _is_consecutive(b, c)):
                        continue
                    if a.meeting_type == 'lecture' and b.meeting_type == 'lecture' and c.meeting_type == 'lab':
                        out.append((key, a, b, c))
            return out

        prof_hits = find(by_prof_day)
        sect_hits = find(by_sect_day)

        print(f"run_id={args.run_id}")
        print(f"generated_schedules_rows={len(rows)}")
        print(f"professor_llab_triplets={len(prof_hits)}")
        print(f"section_llab_triplets={len(sect_hits)}")

        def show(title: str, hits: list[tuple[tuple[Any, str], Row, Row, Row]]) -> None:
            if not hits:
                return
            print(f"\n{title} (showing up to {args.top}):")
            for (gid, day), a, b, c in hits[: args.top]:
                print(
                    f"- group={gid} day={day}  "
                    f"{a.start_time}-{a.end_time} {a.meeting_type} {a.course_code} | "
                    f"{b.start_time}-{b.end_time} {b.meeting_type} {b.course_code} | "
                    f"{c.start_time}-{c.end_time} {c.meeting_type} {c.course_code}"
                )

        show("Professor", prof_hits)
        show("Section", sect_hits)

        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
