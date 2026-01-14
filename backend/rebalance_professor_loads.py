"""Rebalance professor teaching loads for a term.

This script redistributes `course_offerings.professor_id` assignments to better balance
teaching units across professors, while respecting:
- `Professor.max_teaching_units` (hard cap)
- `Professor.min_teaching_units` (best-effort floor)
- Offering eligibility rule (same rule enforced by the API):
  - professor.department_id must equal offering.department_id OR
  - professor.department_id must be present in course_departments for the course

It can also attempt to assign remaining unassigned offerings.

By default it only moves offerings that are NOT locked. Use `--include-locked` if you
want it to rebalance assignments that were previously locked by auto-assignment.

Examples (repo root):
  # Dry-run for a term
  python backend/rebalance_professor_loads.py --academic-year 2025 --semester 1 --department-code CPE --include-locked --dry-run

  # Apply
  python backend/rebalance_professor_loads.py --academic-year 2025 --semester 1 --department-code CPE --include-locked --apply

Docker/local MySQL notes:
- If you use docker-compose, host MySQL is typically on localhost:3307.
  Set env vars before running:
    $env:DB_HOST='localhost'; $env:DB_PORT='3307'
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import func

from app.database import get_db_session
from app import models


@dataclass
class ProfessorLoad:
    professor_id: int
    department_id: str
    name: str
    min_units: int
    max_units: int
    units: int


@dataclass
class OfferingInfo:
    offering_id: int
    course_id: int
    department_id: str
    academic_year: int
    semester: int
    section_id: str
    units: int
    is_locked: bool
    professor_id: int | None
    course_code: str


def _find_department_id(db, *, department_code: str) -> str:
    code = str(department_code or "").strip()
    row = (
        db.query(models.Department.department_id, models.Department.department_code)
        .filter(func.upper(models.Department.department_code) == func.upper(code))
        .first()
    )
    if row is not None:
        return str(row[0])

    row2 = (
        db.query(models.Department.department_id)
        .filter(func.upper(models.Department.department_id) == func.upper(code))
        .first()
    )
    if row2 is not None:
        return str(row2[0])

    raise SystemExit(f"Department not found for code/id: {department_code!r}")


def _infer_latest_term(db) -> tuple[int, int] | None:
    row = (
        db.query(models.CourseOffering.academic_year, models.CourseOffering.semester)
        .order_by(models.CourseOffering.academic_year.desc(), models.CourseOffering.semester.desc())
        .first()
    )
    if not row:
        return None
    ay, sem = row
    if ay is None or sem is None:
        return None
    return int(ay), int(sem)


def _course_units(course: models.Course | None) -> int:
    if not course:
        return 3
    pay = getattr(course, "pay_units", None)
    units = getattr(course, "units", None)
    try:
        if pay is not None:
            return int(pay)
    except Exception:
        pass
    try:
        if units is not None:
            return int(units)
    except Exception:
        pass
    return 3


def _prof_name(p: models.Professor) -> str:
    first = str(getattr(p, "first_name", "") or "").strip()
    last = str(getattr(p, "last_name", "") or "").strip()
    return (f"{last}, {first}" if last or first else str(getattr(p, "employee_id", "") or "")).strip(", ")


def rebalance_professor_loads(
    *,
    academic_year: int | None,
    semester: int | None,
    department_code: str | None,
    include_locked: bool,
    fill_unassigned: bool,
    apply: bool,
) -> int:
    with get_db_session() as db:
        inferred = _infer_latest_term(db)
        if inferred is None:
            raise SystemExit("No course_offerings found; cannot infer a term")

        ay = int(academic_year) if academic_year is not None else inferred[0]
        sem = int(semester) if semester is not None else inferred[1]
        if sem not in (1, 2):
            raise SystemExit("semester must be 1 or 2")

        dept_id: str | None = None
        if department_code:
            dept_id = _find_department_id(db, department_code=department_code)

        print(f"Term: AY={ay}, Sem={sem}")
        if dept_id:
            print(f"Department filter: {department_code} (department_id={dept_id})")

        # course_departments mapping (eligibility)
        course_depts: dict[int, set[str]] = defaultdict(set)
        for cid, did in db.query(models.CourseDepartment.course_id, models.CourseDepartment.department_id).all():
            course_depts[int(cid)].add(str(did))

        # Professors in relevant departments (if dept filter, still include cross-dept elig)
        prof_q = db.query(models.Professor)
        if dept_id:
            # still load all professors; cross-dept eligible is based on course_depts
            prof_q = db.query(models.Professor)
        professors = prof_q.all()
        if not professors:
            print("No professors found.")
            return 0

        prof_by_dept: dict[str, list[models.Professor]] = defaultdict(list)
        for p in professors:
            prof_by_dept[str(p.department_id)].append(p)

        # Offerings for term
        off_q = (
            db.query(models.CourseOffering, models.Course)
            .join(models.Course, models.Course.course_id == models.CourseOffering.course_id)
            .filter(models.CourseOffering.academic_year == ay)
            .filter(models.CourseOffering.semester == sem)
        )
        if dept_id:
            off_q = off_q.filter(models.CourseOffering.department_id == str(dept_id))

        offerings: list[OfferingInfo] = []
        for off, course in off_q.all():
            offerings.append(
                OfferingInfo(
                    offering_id=int(off.offering_id),
                    course_id=int(off.course_id),
                    department_id=str(off.department_id),
                    academic_year=int(off.academic_year),
                    semester=int(off.semester),
                    section_id=str(off.section_id or ""),
                    units=_course_units(course),
                    is_locked=bool(getattr(off, "is_professor_locked", False)),
                    professor_id=(int(off.professor_id) if off.professor_id is not None else None),
                    course_code=str(getattr(course, "course_code", "") or ""),
                )
            )

        if not offerings:
            print("No offerings found for filter.")
            return 0

        # Build initial loads
        loads: dict[int, ProfessorLoad] = {}
        for p in professors:
            pid = int(p.professor_id)
            loads[pid] = ProfessorLoad(
                professor_id=pid,
                department_id=str(p.department_id),
                name=_prof_name(p),
                min_units=int(getattr(p, "min_teaching_units", 0) or 0),
                max_units=int(getattr(p, "max_teaching_units", 0) or 0),
                units=0,
            )

        def recompute_loads() -> None:
            for pl in loads.values():
                pl.units = 0
            for o in offerings:
                if o.professor_id is None:
                    continue
                if o.professor_id in loads:
                    loads[o.professor_id].units += int(o.units)

        recompute_loads()

        # Helper: eligible professor ids for an offering
        def eligible_professors(o: OfferingInfo) -> list[int]:
            allowed_depts = set(course_depts.get(int(o.course_id), set()))
            if o.department_id:
                allowed_depts.add(str(o.department_id))

            eligible: list[int] = []
            # prefer same dept first
            for p in prof_by_dept.get(str(o.department_id), []):
                eligible.append(int(p.professor_id))
            # then cross-dept based on course_departments
            for did in allowed_depts:
                if str(did) == str(o.department_id):
                    continue
                for p in prof_by_dept.get(str(did), []):
                    eligible.append(int(p.professor_id))

            # de-dupe preserve order
            seen: set[int] = set()
            out: list[int] = []
            for pid in eligible:
                if pid in seen:
                    continue
                seen.add(pid)
                out.append(pid)
            return out

        def can_take(pid: int, cost: int) -> bool:
            pl = loads.get(pid)
            if not pl:
                return False
            if pl.max_units > 0 and pl.units + cost > pl.max_units:
                return False
            return True

        def would_break_min(pid: int, cost: int) -> bool:
            pl = loads.get(pid)
            if not pl:
                return False
            # if min is 0, ignore
            if pl.min_units <= 0:
                return False
            return (pl.units - cost) < pl.min_units

        # Summary before
        relevant_loads = [pl for pl in loads.values() if pl.units > 0 or pl.max_units > 0]
        total_units = sum(o.units for o in offerings if o.professor_id is not None)
        unassigned_before = sum(1 for o in offerings if o.professor_id is None)
        active_prof_ids = sorted({o.professor_id for o in offerings if o.professor_id is not None and o.professor_id in loads})
        n_active = len(active_prof_ids) if active_prof_ids else 0
        target = (total_units / float(n_active)) if n_active else 0.0

        def stats(label: str) -> None:
            assigned_units = [loads[pid].units for pid in active_prof_ids]
            if not assigned_units:
                print(f"{label}: no assigned professors")
                return
            print(f"{label}: professors={len(assigned_units)} total_units={total_units} target≈{target:.2f}")
            print(f"{label}: min={min(assigned_units)} max={max(assigned_units)} spread={max(assigned_units)-min(assigned_units)}")

        stats("BEFORE")
        print(f"BEFORE: unassigned_offerings={unassigned_before}")

        # Step 1: optionally fill unassigned offerings
        filled = 0
        if fill_unassigned:
            for o in offerings:
                if o.professor_id is not None:
                    continue
                if o.is_locked and not include_locked:
                    continue
                elig = eligible_professors(o)
                # pick least-loaded eligible
                best: int | None = None
                best_units: int | None = None
                for pid in elig:
                    if not can_take(pid, o.units):
                        continue
                    cur = loads[pid].units
                    if best_units is None or cur < best_units:
                        best_units = cur
                        best = pid
                if best is None:
                    continue
                o.professor_id = int(best)
                loads[int(best)].units += int(o.units)
                filled += 1

        # Step 2: rebalance moves
        movable = [o for o in offerings if o.professor_id is not None and (include_locked or not o.is_locked)]

        moves: list[tuple[int, int, int, int]] = []  # (offering_id, from_pid, to_pid, units)

        # Greedy: move from most-loaded to least-loaded if it reduces spread.
        max_iters = 5000
        for _ in range(max_iters):
            # active professors after fill
            active_prof_ids = sorted({o.professor_id for o in offerings if o.professor_id is not None and o.professor_id in loads})
            if not active_prof_ids:
                break

            # Most and least loaded
            most = max(active_prof_ids, key=lambda pid: loads[pid].units)
            least = min(active_prof_ids, key=lambda pid: loads[pid].units)
            if most == least:
                break

            spread = loads[most].units - loads[least].units
            if spread <= 1:
                break

            moved_this_round = False

            # Consider offerings of the most-loaded professor, largest units first.
            candidates = [o for o in movable if o.professor_id == most]
            candidates.sort(key=lambda o: o.units, reverse=True)

            for o in candidates:
                cost = int(o.units)
                # Try least-loaded first; if not eligible, try other underloaded profs.
                elig = eligible_professors(o)
                # Order elig by current load ascending
                elig_sorted = sorted(elig, key=lambda pid: loads.get(pid).units if pid in loads else 10**9)

                for to_pid in elig_sorted:
                    if to_pid == most:
                        continue
                    if to_pid not in loads:
                        continue
                    if not can_take(to_pid, cost):
                        continue
                    if would_break_min(most, cost):
                        continue

                    before_diff = loads[most].units - loads[to_pid].units
                    after_diff = (loads[most].units - cost) - (loads[to_pid].units + cost)
                    if abs(after_diff) >= abs(before_diff):
                        continue

                    # Apply move in-memory
                    o.professor_id = int(to_pid)
                    loads[most].units -= cost
                    loads[to_pid].units += cost
                    moves.append((o.offering_id, int(most), int(to_pid), cost))
                    moved_this_round = True
                    break

                if moved_this_round:
                    break

            if not moved_this_round:
                break

        # Summary after
        total_units = sum(o.units for o in offerings if o.professor_id is not None)
        active_prof_ids = sorted({o.professor_id for o in offerings if o.professor_id is not None and o.professor_id in loads})
        n_active = len(active_prof_ids) if active_prof_ids else 0
        target = (total_units / float(n_active)) if n_active else 0.0

        stats("AFTER")
        unassigned_after = sum(1 for o in offerings if o.professor_id is None)
        print(f"AFTER: unassigned_offerings={unassigned_after}")
        print("=")
        print(f"Filled previously unassigned: {filled}")
        print(f"Moves applied: {len(moves)}")

        if moves:
            print("Move preview (first 30):")
            for (oid, from_pid, to_pid, units) in moves[:30]:
                print(f"- offering_id={oid}: {from_pid} -> {to_pid} (units={units})")
            if len(moves) > 30:
                print("... (truncated)")

        if not apply:
            print("DRY RUN: no changes were applied (use --apply to commit).")
            return 0

        # Apply changes to DB
        by_off_id = {o.offering_id: o for o in offerings}
        db_offs = (
            db.query(models.CourseOffering)
            .filter(models.CourseOffering.academic_year == ay)
            .filter(models.CourseOffering.semester == sem)
        )
        if dept_id:
            db_offs = db_offs.filter(models.CourseOffering.department_id == str(dept_id))
        db_offs = db_offs.all()

        updated = 0
        for db_off in db_offs:
            oid = int(db_off.offering_id)
            new = by_off_id.get(oid)
            if not new:
                continue
            old_pid = int(db_off.professor_id) if db_off.professor_id is not None else None
            if old_pid != new.professor_id:
                db_off.professor_id = new.professor_id
                # Keep it locked once assigned/rebalanced.
                db_off.is_professor_locked = True if new.professor_id is not None else bool(getattr(db_off, "is_professor_locked", False))
                db.add(db_off)
                updated += 1

        if updated:
            db.commit()

        print(f"Applied updates: {updated} offerings")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Rebalance professor teaching units for a term")
    parser.add_argument("--academic-year", type=int, default=None)
    parser.add_argument("--semester", type=int, default=None)
    parser.add_argument("--department-code", type=str, default=None)
    parser.add_argument("--include-locked", action="store_true", help="Allow moving locked offerings")
    parser.add_argument("--no-fill-unassigned", action="store_true", help="Do not attempt to assign unassigned offerings")

    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="Commit changes")
    mode.add_argument("--dry-run", action="store_true", help="Preview changes (default)")

    args = parser.parse_args()

    apply = bool(args.apply)
    if not args.apply and not args.dry_run:
        apply = False

    return rebalance_professor_loads(
        academic_year=(int(args.academic_year) if args.academic_year is not None else None),
        semester=(int(args.semester) if args.semester is not None else None),
        department_code=(str(args.department_code) if args.department_code else None),
        include_locked=bool(args.include_locked),
        fill_unassigned=not bool(args.no_fill_unassigned),
        apply=apply,
    )


if __name__ == "__main__":
    raise SystemExit(main())
