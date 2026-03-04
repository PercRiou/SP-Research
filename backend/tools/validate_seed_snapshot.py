"""Validate (and optionally de-duplicate) a seed snapshot JSON.

This is meant for ensuring `backend/seed_data/final_seed_snapshot.json` is:
- Complete: required top-level arrays exist
- Referentially consistent: foreign-key-like references resolve within the snapshot
- Free of duplicates (by natural keys)

Usage (repo root):
  python backend/tools/validate_seed_snapshot.py --in backend/seed_data/_export_from_db.json
  python backend/tools/validate_seed_snapshot.py --in backend/seed_data/_export_from_db.json --dedupe --out backend/seed_data/final_seed_snapshot.json

Exit codes:
- 0: OK
- 1: validation errors
- 2: invalid args / unreadable file
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable


def _load(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _dump(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)


@dataclass(frozen=True)
class TimeslotKey:
    day_of_week: str
    start_time: str
    end_time: str


def _ts_key(ts: dict[str, Any] | None) -> TimeslotKey | None:
    if not ts:
        return None
    day = str(ts.get("day_of_week") or "").strip()
    st = str(ts.get("start_time") or "").strip()
    et = str(ts.get("end_time") or "").strip()
    if not (day and st and et):
        return None
    return TimeslotKey(day_of_week=day, start_time=st, end_time=et)


def _dedupe(items: list[dict[str, Any]], key_fn: Callable[[dict[str, Any]], Any]) -> tuple[list[dict[str, Any]], list[Any]]:
    seen: set[Any] = set()
    out: list[dict[str, Any]] = []
    dup_keys: list[Any] = []
    for it in items:
        k = key_fn(it)
        if k in seen:
            dup_keys.append(k)
            continue
        seen.add(k)
        out.append(it)
    return out, dup_keys


def _require_list(d: dict[str, Any], k: str) -> list[dict[str, Any]]:
    v = d.get(k)
    if v is None:
        raise KeyError(f"Missing top-level key: {k}")
    if not isinstance(v, list):
        raise TypeError(f"Expected list for key {k}, got {type(v).__name__}")
    # Keep it typed-ish.
    return [x for x in v if isinstance(x, dict)]


def validate(snapshot: dict[str, Any]) -> tuple[list[str], dict[str, int], dict[str, int]]:
    errors: list[str] = []

    # Required top-level arrays.
    required_keys = [
        "departments",
        "timeslots",
        "custodians",
        "rooms",
        "room_department",
        "professors",
        "professor_departments",
        "professor_timeslots",
        "courses",
        "course_departments",
        "course_rooms",
        "course_timeslots",
        "course_offerings",
        "violation_rules",
    ]

    counts: dict[str, int] = {}
    dup_counts: dict[str, int] = {}

    try:
        departments = _require_list(snapshot, "departments")
        timeslots = _require_list(snapshot, "timeslots")
        custodians = _require_list(snapshot, "custodians")
        rooms = _require_list(snapshot, "rooms")
        room_department = _require_list(snapshot, "room_department")
        professors = _require_list(snapshot, "professors")
        professor_departments = _require_list(snapshot, "professor_departments")
        professor_timeslots = _require_list(snapshot, "professor_timeslots")
        courses = _require_list(snapshot, "courses")
        course_departments = _require_list(snapshot, "course_departments")
        course_rooms = _require_list(snapshot, "course_rooms")
        course_timeslots = _require_list(snapshot, "course_timeslots")
        course_offerings = _require_list(snapshot, "course_offerings")
        course_offering_professors = (
            _require_list(snapshot, "course_offering_professors") if "course_offering_professors" in snapshot else []
        )
        violation_rules = _require_list(snapshot, "violation_rules")
    except Exception as e:
        return [str(e)], {}, {}

    for k in required_keys:
        counts[k] = len(snapshot.get(k) or [])

    # Optional arrays
    if "course_offering_professors" in snapshot:
        counts["course_offering_professors"] = len(snapshot.get("course_offering_professors") or [])

    # Build lookup sets
    dept_ids = {str(d.get("department_id")) for d in departments if d.get("department_id") is not None}
    room_codes = {str(r.get("room_code")) for r in rooms if r.get("room_code")}
    prof_emp_ids = {str(p.get("employee_id")) for p in professors if p.get("employee_id")}
    course_codes = {str(c.get("course_code")) for c in courses if c.get("course_code")}
    ts_keys = {_ts_key(t) for t in timeslots}
    ts_keys.discard(None)

    # Duplicates by natural keys
    _, dup = _dedupe(departments, lambda d: str(d.get("department_id")))
    dup_counts["departments"] = len(dup)

    _, dup = _dedupe(timeslots, lambda t: (_ts_key(t) or ""))
    dup_counts["timeslots"] = len(dup)

    _, dup = _dedupe(custodians, lambda c: str(c.get("employee_id")))
    dup_counts["custodians"] = len(dup)

    _, dup = _dedupe(rooms, lambda r: str(r.get("room_code")))
    dup_counts["rooms"] = len(dup)

    _, dup = _dedupe(room_department, lambda rd: (str(rd.get("room_code")), str(rd.get("department_id"))))
    dup_counts["room_department"] = len(dup)

    _, dup = _dedupe(professors, lambda p: str(p.get("employee_id")))
    dup_counts["professors"] = len(dup)

    _, dup = _dedupe(
        professor_departments,
        lambda pd: (str(pd.get("professor_employee_id")), str(pd.get("department_id"))),
    )
    dup_counts["professor_departments"] = len(dup)

    _, dup = _dedupe(
        professor_timeslots,
        lambda pt: (str(pt.get("professor_employee_id")), _ts_key(pt.get("timeslot")), str(pt.get("constraint_type"))),
    )
    dup_counts["professor_timeslots"] = len(dup)

    _, dup = _dedupe(courses, lambda c: str(c.get("course_code")))
    dup_counts["courses"] = len(dup)

    _, dup = _dedupe(course_departments, lambda cd: (str(cd.get("course_code")), str(cd.get("department_id"))))
    dup_counts["course_departments"] = len(dup)

    _, dup = _dedupe(course_rooms, lambda cr: (str(cr.get("course_code")), str(cr.get("room_code")), str(cr.get("meeting_type"))))
    dup_counts["course_rooms"] = len(dup)

    _, dup = _dedupe(
        course_timeslots,
        lambda ct: (str(ct.get("course_code")), _ts_key(ct.get("timeslot")), str(ct.get("meeting_type"))),
    )
    dup_counts["course_timeslots"] = len(dup)

    _, dup = _dedupe(
        course_offerings,
        lambda o: (
            str(o.get("course_code")),
            int(o.get("academic_year") or 0),
            int(o.get("semester") or 0),
            str(o.get("section_id")),
            str(o.get("department_id")),
        ),
    )
    dup_counts["course_offerings"] = len(dup)

    if course_offering_professors:
        _, dup = _dedupe(
            course_offering_professors,
            lambda cop: (
                str(cop.get("course_code")),
                int(cop.get("academic_year") or 0),
                int(cop.get("semester") or 0),
                str(cop.get("section_id")),
                str(cop.get("department_id")),
                str(cop.get("professor_employee_id")),
            ),
        )
        dup_counts["course_offering_professors"] = len(dup)
    else:
        dup_counts["course_offering_professors"] = 0

    _, dup = _dedupe(violation_rules, lambda r: str(r.get("rule_code")))
    dup_counts["violation_rules"] = len(dup)

    # FK-like checks
    def _expect(cond: bool, msg: str) -> None:
        if not cond:
            errors.append(msg)

    for rd in room_department:
        _expect(str(rd.get("room_code")) in room_codes, f"room_department references missing room_code={rd.get('room_code')}")
        _expect(str(rd.get("department_id")) in dept_ids, f"room_department references missing department_id={rd.get('department_id')}")

    for pt in professor_timeslots:
        pid = str(pt.get("professor_employee_id"))
        _expect(pid in prof_emp_ids, f"professor_timeslots references missing professor_employee_id={pid}")
        tsk = _ts_key(pt.get("timeslot"))
        _expect(tsk in ts_keys, f"professor_timeslots references missing timeslot={pt.get('timeslot')}")

    for pd in professor_departments:
        pe = str(pd.get("professor_employee_id"))
        dept = str(pd.get("department_id"))
        _expect(pe in prof_emp_ids, f"professor_departments references missing professor_employee_id={pe}")
        _expect(dept in dept_ids, f"professor_departments references missing department_id={dept}")

    for cd in course_departments:
        cc = str(cd.get("course_code"))
        _expect(cc in course_codes, f"course_departments references missing course_code={cc}")
        _expect(str(cd.get("department_id")) in dept_ids, f"course_departments references missing department_id={cd.get('department_id')}")

    for cr in course_rooms:
        cc = str(cr.get("course_code"))
        rc = str(cr.get("room_code"))
        _expect(cc in course_codes, f"course_rooms references missing course_code={cc}")
        _expect(rc in room_codes, f"course_rooms references missing room_code={rc}")

    for ct in course_timeslots:
        cc = str(ct.get("course_code"))
        _expect(cc in course_codes, f"course_timeslots references missing course_code={cc}")
        tsk = _ts_key(ct.get("timeslot"))
        _expect(tsk in ts_keys, f"course_timeslots references missing timeslot={ct.get('timeslot')}")

    for o in course_offerings:
        cc = str(o.get("course_code"))
        _expect(cc in course_codes, f"course_offerings references missing course_code={cc}")
        _expect(str(o.get("department_id")) in dept_ids, f"course_offerings references missing department_id={o.get('department_id')}")

        pe = o.get("professor_employee_id")
        if pe is not None:
            _expect(str(pe) in prof_emp_ids, f"course_offerings references missing professor_employee_id={pe}")

        for k in ("locked_lecture_room_code", "locked_lab_room_code"):
            rc = o.get(k)
            if rc is not None:
                _expect(str(rc) in room_codes, f"course_offerings references missing {k}={rc}")

        for k in ("locked_lecture_timeslot", "locked_lab_timeslot"):
            ts = o.get(k)
            if ts is not None:
                _expect(_ts_key(ts) in ts_keys, f"course_offerings references missing {k}={ts}")

    offering_keys = {
        (
            str(o.get("course_code")),
            int(o.get("academic_year") or 0),
            int(o.get("semester") or 0),
            str(o.get("section_id")),
            str(o.get("department_id")),
        )
        for o in course_offerings
        if o.get("course_code")
    }

    for cop in course_offering_professors:
        ok = (
            str(cop.get("course_code")),
            int(cop.get("academic_year") or 0),
            int(cop.get("semester") or 0),
            str(cop.get("section_id")),
            str(cop.get("department_id")),
        )
        _expect(ok in offering_keys, f"course_offering_professors references missing offering key={ok}")
        pe = str(cop.get("professor_employee_id"))
        _expect(pe in prof_emp_ids, f"course_offering_professors references missing professor_employee_id={pe}")

    # Completeness: every course has at least one department mapping
    mapped_courses = {str(cd.get("course_code")) for cd in course_departments if cd.get("course_code")}
    missing_map = sorted(cc for cc in course_codes if cc not in mapped_courses)
    if missing_map:
        errors.append(f"Courses without department mapping: {missing_map[:50]}" + (" ..." if len(missing_map) > 50 else ""))

    return errors, counts, dup_counts


def dedupe_snapshot(snapshot: dict[str, Any]) -> tuple[dict[str, Any], dict[str, int]]:
    cleaned = dict(snapshot)
    removed: dict[str, int] = {}

    def do_list(key: str, key_fn: Callable[[dict[str, Any]], Any]) -> None:
        items = list(cleaned.get(key) or [])
        if not items:
            removed[key] = 0
            return
        deduped, dup = _dedupe([x for x in items if isinstance(x, dict)], key_fn)
        cleaned[key] = deduped
        removed[key] = len(dup)

    do_list("departments", lambda d: str(d.get("department_id")))
    do_list("timeslots", lambda t: (_ts_key(t) or ""))
    do_list("custodians", lambda c: str(c.get("employee_id")))
    do_list("rooms", lambda r: str(r.get("room_code")))
    do_list("room_department", lambda rd: (str(rd.get("room_code")), str(rd.get("department_id"))))
    do_list("professors", lambda p: str(p.get("employee_id")))
    do_list("professor_departments", lambda pd: (str(pd.get("professor_employee_id")), str(pd.get("department_id"))))
    do_list("professor_timeslots", lambda pt: (str(pt.get("professor_employee_id")), _ts_key(pt.get("timeslot")), str(pt.get("constraint_type"))))
    do_list("courses", lambda c: str(c.get("course_code")))
    do_list("course_departments", lambda cd: (str(cd.get("course_code")), str(cd.get("department_id"))))
    do_list("course_rooms", lambda cr: (str(cr.get("course_code")), str(cr.get("room_code")), str(cr.get("meeting_type"))))
    do_list("course_timeslots", lambda ct: (str(ct.get("course_code")), _ts_key(ct.get("timeslot")), str(ct.get("meeting_type"))))
    do_list(
        "course_offerings",
        lambda o: (
            str(o.get("course_code")),
            int(o.get("academic_year") or 0),
            int(o.get("semester" ) or 0),
            str(o.get("section_id")),
            str(o.get("department_id")),
        ),
    )

    if "course_offering_professors" in cleaned:
        do_list(
            "course_offering_professors",
            lambda cop: (
                str(cop.get("course_code")),
                int(cop.get("academic_year") or 0),
                int(cop.get("semester") or 0),
                str(cop.get("section_id")),
                str(cop.get("department_id")),
                str(cop.get("professor_employee_id")),
            ),
        )
    do_list("violation_rules", lambda r: str(r.get("rule_code")))

    return cleaned, removed


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--in", dest="in_path", default="backend/seed_data/final_seed_snapshot.json")
    p.add_argument("--out", dest="out_path", default="")
    p.add_argument("--dedupe", action="store_true")
    args = p.parse_args(argv)

    in_path = Path(args.in_path)
    if not in_path.exists():
        print(f"Input not found: {in_path}")
        return 2

    try:
        snap = _load(in_path)
    except Exception as e:
        print(f"Failed to read JSON: {e}")
        return 2

    if args.dedupe:
        snap, removed = dedupe_snapshot(snap)
        for k, v in sorted(removed.items(), key=lambda kv: kv[0]):
            if v:
                print(f"dedupe: removed {v} duplicate(s) from {k}")

    errors, counts, dup_counts = validate(snap)

    print("Counts:")
    for k in sorted(counts.keys()):
        print(f"- {k}: {counts[k]}")

    print("Duplicate counts (by natural keys):")
    for k in sorted(dup_counts.keys()):
        print(f"- {k}: {dup_counts[k]}")

    if errors:
        print("Errors:")
        for e in errors[:200]:
            print(f"- {e}")
        if len(errors) > 200:
            print(f"... ({len(errors) - 200} more)")

    if args.dedupe:
        out_path = Path(args.out_path) if args.out_path else in_path
        _dump(out_path, snap)
        print(f"Wrote: {out_path}")

    if errors:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
