import argparse
import os
import sys
from collections import defaultdict

# Allow running from repo root (so `app` imports resolve like other debug scripts)
sys.path.append(os.getcwd())

from app.database import SessionLocal  # noqa: E402
from app import models  # noqa: E402
from app.utils.identity import normalize_employee_id  # noqa: E402


def _prof_label(p: models.Professor) -> str:
    # Canonical schema uses first_name/last_name.
    last_name = str(getattr(p, "last_name", "") or "").strip()
    first_name = str(getattr(p, "first_name", "") or "").strip()
    if last_name or first_name:
        return (f"{last_name}, {first_name}").strip().strip(",")
    return f"professor_id={p.professor_id}"


def verify_professors(*, academic_year: int, semester: int, professor_id: int | None, show_offerings: bool) -> int:
    db = SessionLocal()
    try:
        # Basic integrity checks
        profs = db.query(models.Professor).all()
        if not profs:
            print("No professors found.")
            return 1

        # 1) Duplicate/invalid employee_id (identity hygiene)
        by_emp: dict[str, list[int]] = defaultdict(list)
        missing_emp: list[int] = []
        for p in profs:
            emp = normalize_employee_id(getattr(p, "employee_id", None))
            if not emp:
                missing_emp.append(int(p.professor_id))
                continue
            by_emp[emp].append(int(p.professor_id))

        dup_emp = {emp: ids for emp, ids in by_emp.items() if len(ids) > 1}

        # 2) Teaching unit totals per professor for the term
        off_q = (
            db.query(models.CourseOffering)
            .filter(models.CourseOffering.academic_year == academic_year)
            .filter(models.CourseOffering.semester == semester)
        )
        if professor_id is not None:
            off_q = off_q.filter(models.CourseOffering.professor_id == professor_id)

        offerings = off_q.all()
        offerings_by_prof: dict[int, list[models.CourseOffering]] = defaultdict(list)
        for off in offerings:
            if off.professor_id is None:
                continue
            offerings_by_prof[int(off.professor_id)].append(off)

        prof_by_id = {int(p.professor_id): p for p in profs}

        rows: list[dict[str, object]] = []
        for pid, offs in offerings_by_prof.items():
            p = prof_by_id.get(pid)
            if not p:
                continue

            # Distinct offerings only (mirrors validator SC2 behavior)
            seen_off_ids: set[int] = set()
            total_units = 0
            for off in offs:
                oid = int(off.offering_id)
                if oid in seen_off_ids:
                    continue
                seen_off_ids.add(oid)
                course = off.course
                if course is None:
                    continue
                pay_units = getattr(course, "pay_units", None)
                if pay_units is None:
                    pay_units = getattr(course, "units", 0)
                total_units += int(pay_units or 0)

            max_units = int(getattr(p, "max_teaching_units", 27) or 27)
            min_units = int(getattr(p, "min_teaching_units", 0) or 0)

            rows.append(
                {
                    "professor_id": pid,
                    "name": _prof_label(p),
                    "employee_id": normalize_employee_id(getattr(p, "employee_id", None)) or "",
                    "department_id": str(getattr(p, "department_id", "") or ""),
                    "offering_count": len(seen_off_ids),
                    "total_units": total_units,
                    "min_units": min_units,
                    "max_units": max_units,
                    "over_by": max(0, total_units - max_units),
                    "under_by": max(0, min_units - total_units),
                }
            )

        rows.sort(key=lambda r: (int(r["over_by"]), int(r["total_units"])), reverse=True)

        print(f"Professor verification for AY={academic_year} Semester={semester}")
        print("=")

        if dup_emp:
            print("\nIdentity issues: duplicate employee_id")
            for emp, ids in sorted(dup_emp.items(), key=lambda kv: kv[0]):
                names = ", ".join(_prof_label(prof_by_id[i]) for i in ids if i in prof_by_id)
                print(f"- {emp}: professor_ids={ids} ({names})")

        if missing_emp:
            print("\nIdentity issues: missing/blank employee_id")
            for pid in sorted(missing_emp):
                p = prof_by_id.get(pid)
                print(f"- professor_id={pid}: name={_prof_label(p) if p else ''}")

        if not rows:
            if professor_id is None:
                print("\nNo offerings found for this term.")
            else:
                print(f"\nNo offerings found for professor_id={professor_id} in this term.")
            return 0

        print("\nTeaching load (units = sum of course.pay_units (or units) per distinct offering/section)")
        print("prof_id | name | dept | offerings | units | min..max | over")
        for r in rows:
            print(
                f"{r['professor_id']:>6} | {r['name']} | {r['department_id']} | {r['offering_count']:>9} | {r['total_units']:>5} | "
                f"{r['min_units']}..{r['max_units']} | {r['over_by']:>4}"
            )

        if show_offerings:
            print("\nOfferings breakdown")
            for r in rows:
                pid = int(r["professor_id"])
                p_offs = offerings_by_prof.get(pid, [])
                # Distinct offerings
                p_offs_sorted = sorted(p_offs, key=lambda o: (str(getattr(o.course, 'course_code', '') or ''), str(o.section_id or '')))
                seen: set[int] = set()
                print(f"\n- {_prof_label(prof_by_id[pid])} (professor_id={pid})")
                for off in p_offs_sorted:
                    oid = int(off.offering_id)
                    if oid in seen:
                        continue
                    seen.add(oid)
                    course = off.course
                    code = str(getattr(course, "course_code", "") or "") if course else ""
                    units = 0
                    if course is not None:
                        pay_units = getattr(course, "pay_units", None)
                        if pay_units is None:
                            pay_units = getattr(course, "units", 0)
                        units = int(pay_units or 0)
                    sec = str(getattr(off, "section_id", "") or "")
                    m = []
                    if int(getattr(course, "lecture_hours", 0) or 0) > 0:
                        m.append(f"Lec={int(course.lecture_hours)}h")
                    if int(getattr(course, "lab_hours", 0) or 0) > 0:
                        m.append(f"Lab={int(course.lab_hours)}h")
                    hours = (", ".join(m)) if m else ""
                    print(f"  - offering_id={oid}: {code} section={sec} units={units} {hours}")

        return 0
    finally:
        db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify professors (identity + teaching units) for a term.")
    parser.add_argument("--year", type=int, required=True, help="Academic year (e.g., 2025)")
    parser.add_argument("--semester", type=int, required=True, help="Semester number (e.g., 1)")
    parser.add_argument("--professor-id", type=int, default=None, help="Optional professor_id to focus on")
    parser.add_argument("--show-offerings", action="store_true", help="Show per-offering breakdown")

    args = parser.parse_args()

    # Match existing debug defaults for local Docker MySQL.
    os.environ.setdefault("DB_HOST", "localhost")
    os.environ.setdefault("DB_PORT", "3307")
    os.environ.setdefault("DB_PASSWORD", "password")

    return verify_professors(
        academic_year=args.year,
        semester=args.semester,
        professor_id=args.professor_id,
        show_offerings=bool(args.show_offerings),
    )


if __name__ == "__main__":
    raise SystemExit(main())
