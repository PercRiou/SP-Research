"""Prune course_offerings to a cap per year level (data repair).

This is intended to fix infeasible schedules caused by having too many offerings and/or
bad section IDs that create huge HC18 (section overlap) conflicts.

Default behavior:
- DRY RUN unless --apply is provided.
- Drops offerings with generic section IDs like "A" first (since those usually merge
  multiple cohorts into one section, making schedules infeasible).
- Then enforces a cap (default 12) offerings per (department, year_level) for a term.

Examples (repo root):
  # Dry-run on latest term inferred from course_offerings
  python backend/prune_offerings_year_level_cap.py

  # Dry-run for a specific term
  python backend/prune_offerings_year_level_cap.py --academic-year 2025 --semester 1

  # Apply for all departments
  python backend/prune_offerings_year_level_cap.py --academic-year 2025 --semester 1 --apply

  # Apply only for one department
  python backend/prune_offerings_year_level_cap.py --academic-year 2025 --semester 1 --department-code ECE --apply

Docker/local MySQL notes:
- If you use docker-compose, host MySQL is typically on localhost:3307.
  Set env vars before running:
    $env:DB_HOST='localhost'; $env:DB_PORT='3307'
"""

from __future__ import annotations

import argparse
from collections import defaultdict

from sqlalchemy import func

from app.database import get_db_session
from app import models


GENERIC_SECTIONS_DEFAULT = {"A", "(NONE)", ""}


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


def _norm_section(s: str | None) -> str:
    return str(s or "").strip().upper()


def _dept_code_by_id(db) -> dict[str, str]:
    rows = db.query(models.Department.department_id, models.Department.department_code).all()
    out: dict[str, str] = {}
    for did, code in rows:
        out[str(did)] = str(code or did).strip().upper()
    return out


def _pick_target_section(
    *,
    dept_code: str,
    dept_id: str,
    year_level: int,
    non_generic_sections: list[str],
) -> str | None:
    """Choose the canonical section to merge generic offerings into."""
    preferred = [f"{dept_code}{year_level}A", f"{dept_id.upper()}{year_level}A"]
    for cand in preferred:
        if cand in non_generic_sections:
            return cand
    if non_generic_sections:
        # Fall back to lexicographically smallest to keep behavior deterministic.
        return sorted(non_generic_sections)[0]
    return None


def prune_offerings(
    *,
    academic_year: int | None,
    semester: int | None,
    department_code: str | None,
    max_offerings_per_year_level: int,
    drop_generic_sections: bool,
    merge_generic_sections: bool,
    apply: bool,
    preview_limit: int,
) -> int:
    with get_db_session() as db:
        inferred = _infer_latest_term(db)
        if inferred is None:
            raise SystemExit("No course_offerings found; cannot infer term")

        ay = int(academic_year) if academic_year is not None else inferred[0]
        sem = int(semester) if semester is not None else inferred[1]
        if sem not in (1, 2):
            raise SystemExit("semester must be 1 or 2")

        dept_id: str | None = None
        dept_code_norm: str | None = None
        if department_code:
            dept_code_norm = str(department_code).strip().upper()
            dept_id = _find_department_id(db, department_code=department_code)

        print(f"Term: AY={ay}, Sem={sem}")
        dept_code_by_id = _dept_code_by_id(db)

        if dept_id:
            print(f"Department filter: {department_code} (department_id={dept_id})")
        print(f"Cap: max_offerings_per_year_level={int(max_offerings_per_year_level)}")
        if drop_generic_sections:
            print(f"Drop generic sections first: {sorted(GENERIC_SECTIONS_DEFAULT)}")
        if merge_generic_sections:
            print("Merge generic offerings into canonical section when possible.")
        print(f"Mode: {'APPLY' if apply else 'DRY RUN'}")

        q = (
            db.query(models.CourseOffering, models.Course)
            .join(models.Course, models.Course.course_id == models.CourseOffering.course_id)
            .filter(models.CourseOffering.academic_year == ay)
            .filter(models.CourseOffering.semester == sem)
        )
        if dept_id:
            q = q.filter(models.CourseOffering.department_id == str(dept_id))

        rows = q.all()
        if not rows:
            print("No offerings for filter.")
            return 0

        # Group offerings by (department_id, year_level)
        grouped: dict[tuple[str, int], list[tuple[models.CourseOffering, models.Course]]] = defaultdict(list)
        for off, course in rows:
            did = str(off.department_id)
            yl = int(getattr(course, "year_level", 0) or 0)
            grouped[(did, yl)].append((off, course))

        keep_ids: set[int] = set()
        delete_ids: set[int] = set()

        move_updates: dict[int, str] = {}
        duplicate_delete_ids: set[int] = set()

        # Phase 1: fix obvious bad data: generic section IDs (like "A") that merge cohorts.
        for (did, yl), items in sorted(grouped.items(), key=lambda kv: (kv[0][0], kv[0][1])):
            by_section: dict[str, list[tuple[models.CourseOffering, models.Course]]] = defaultdict(list)
            for off, course in items:
                by_section[_norm_section(getattr(off, "section_id", None))].append((off, course))

            generic_items = []
            for sec, pairs in by_section.items():
                if sec in GENERIC_SECTIONS_DEFAULT:
                    generic_items.extend(pairs)

            if not generic_items:
                continue

            dept_code = dept_code_by_id.get(str(did), str(did)).strip().upper()
            non_generic_sections = [s for s in by_section.keys() if s not in GENERIC_SECTIONS_DEFAULT]
            target_section = _pick_target_section(
                dept_code=dept_code,
                dept_id=str(did),
                year_level=int(yl),
                non_generic_sections=non_generic_sections,
            )
            if not target_section:
                continue

            for off, course in generic_items:
                oid = int(off.offering_id)
                # If the target already has the same course offering, this generic one is a duplicate.
                exists = (
                    db.query(models.CourseOffering.offering_id)
                    .filter(models.CourseOffering.course_id == int(off.course_id))
                    .filter(models.CourseOffering.academic_year == ay)
                    .filter(models.CourseOffering.semester == sem)
                    .filter(func.upper(models.CourseOffering.section_id) == func.upper(str(target_section)))
                    .first()
                )
                if exists is not None:
                    duplicate_delete_ids.add(oid)
                    continue

                # Otherwise, merge the section ID.
                move_updates[oid] = str(target_section)

        if move_updates or duplicate_delete_ids:
            print(
                f"\nGeneric-section repair: would_move={len(move_updates)} would_delete_duplicates={len(duplicate_delete_ids)}"
                if not apply
                else f"\nGeneric-section repair: moving={len(move_updates)} deleting_duplicates={len(duplicate_delete_ids)}"
            )

        if apply:
            # Apply moves first (so uniqueness checks are stable), then delete duplicates.
            for oid, new_sec in move_updates.items():
                db.query(models.CourseOffering).filter(models.CourseOffering.offering_id == int(oid)).update(
                    {models.CourseOffering.section_id: str(new_sec)},
                    synchronize_session=False,
                )
            if duplicate_delete_ids:
                db.query(models.CourseOffering).filter(
                    models.CourseOffering.offering_id.in_(sorted(duplicate_delete_ids))
                ).delete(synchronize_session=False)
            if move_updates or duplicate_delete_ids:
                db.commit()

            # Refresh the working set after modifications.
            q2 = (
                db.query(models.CourseOffering, models.Course)
                .join(models.Course, models.Course.course_id == models.CourseOffering.course_id)
                .filter(models.CourseOffering.academic_year == ay)
                .filter(models.CourseOffering.semester == sem)
            )
            if dept_id:
                q2 = q2.filter(models.CourseOffering.department_id == str(dept_id))
            rows = q2.all()
            grouped.clear()
            for off, course in rows:
                did2 = str(off.department_id)
                yl2 = int(getattr(course, "year_level", 0) or 0)
                grouped[(did2, yl2)].append((off, course))

        # Phase 2: enforce cap per (department, year_level).
        # In DRY RUN, we simulate the merge by substituting section_id for offerings in `move_updates`.
        for (did, yl), items in sorted(grouped.items(), key=lambda kv: (kv[0][0], kv[0][1])):
            filtered_items: list[tuple[models.CourseOffering, models.Course]] = []
            for off, course in items:
                oid = int(off.offering_id)
                if (not apply) and oid in duplicate_delete_ids:
                    continue
                filtered_items.append((off, course))

            # Partition by (effective) section
            by_section: dict[str, list[tuple[models.CourseOffering, models.Course]]] = defaultdict(list)
            for off, course in filtered_items:
                oid = int(off.offering_id)
                if (not apply) and merge_generic_sections and oid in move_updates:
                    sec = _norm_section(move_updates.get(oid))
                else:
                    sec = _norm_section(getattr(off, "section_id", None))
                by_section[sec].append((off, course))

            total = len(filtered_items)
            if total <= max_offerings_per_year_level:
                for off, _c in filtered_items:
                    oid = int(off.offering_id)
                    if (not apply) and oid in duplicate_delete_ids:
                        continue
                    keep_ids.add(oid)
                continue

            non_generic_sections = [s for s in by_section.keys() if s not in GENERIC_SECTIONS_DEFAULT]
            candidate_sections = non_generic_sections if non_generic_sections else list(by_section.keys())

            # Prefer a "natural" section name like ECE3A / CPE3A.
            preferred_sections: list[str] = []
            dept_code_for_bucket = dept_code_norm or dept_code_by_id.get(str(did), str(did)).strip().upper()
            preferred_sections.append(f"{dept_code_for_bucket}{yl}A")
            preferred_sections.append(f"{str(did).upper()}{yl}A")

            preferred_sections = [s for s in preferred_sections if s in candidate_sections]

            def _sort_key(pair: tuple[models.CourseOffering, models.Course]) -> tuple:
                off, course = pair
                course_code = str(getattr(course, "course_code", "") or "")
                return (course_code, int(off.offering_id))

            chosen: list[tuple[models.CourseOffering, models.Course]] = []

            # 1) Take from preferred section(s) first
            for sec in preferred_sections:
                chosen.extend(sorted(by_section.get(sec, []), key=_sort_key))

            # 2) Then fill from other non-generic sections
            remaining_sections = [s for s in candidate_sections if s not in set(preferred_sections)]
            for sec in sorted(remaining_sections):
                chosen.extend(sorted(by_section.get(sec, []), key=_sort_key))

            # 3) If we still have nothing (shouldn't), fall back to all
            if not chosen:
                for sec in sorted(by_section.keys()):
                    chosen.extend(sorted(by_section.get(sec, []), key=_sort_key))

            # Optionally drop generic-section offerings before capping (should be rare after merge)
            if drop_generic_sections:
                chosen = [pair for pair in chosen if _norm_section(getattr(pair[0], "section_id", None)) not in GENERIC_SECTIONS_DEFAULT]

            # Enforce cap
            kept = chosen[: int(max_offerings_per_year_level)]
            kept_ids_local = {int(off.offering_id) for off, _c in kept}

            for off, _c in filtered_items:
                oid = int(off.offering_id)
                if oid in kept_ids_local:
                    keep_ids.add(oid)
                else:
                    delete_ids.add(oid)

            # Print summary for this bucket
            kept_sections = sorted({_norm_section(off.section_id) for off, _c in kept})
            print(
                f"\n{did} Y{yl}: total_offerings={total} -> keep={len(kept_ids_local)} delete={total - len(kept_ids_local)}; "
                f"kept_sections={kept_sections}"
            )

        # Ensure we never delete ones we chose to keep.
        delete_ids = delete_ids.difference(keep_ids)

        if not delete_ids:
            print("\nNothing to delete; already within caps.")
            return 0

        # Preview deletions
        preview: list[str] = []
        if preview_limit > 0:
            off_rows = (
                db.query(models.CourseOffering, models.Course)
                .join(models.Course, models.Course.course_id == models.CourseOffering.course_id)
                .filter(models.CourseOffering.offering_id.in_(sorted(delete_ids)))
                .all()
            )
            for off, course in off_rows[: int(preview_limit)]:
                preview.append(
                    f"- offering_id={int(off.offering_id)} dept={off.department_id} Y{int(getattr(course,'year_level',0) or 0)} "
                    f"section={_norm_section(off.section_id)} course={getattr(course,'course_code',None)}"
                )

        print(f"\nTotal offerings to delete: {len(delete_ids)}")
        if preview:
            print("Delete preview (first {}):".format(len(preview)))
            print("\n".join(preview))

        if not apply:
            print("\nDRY RUN: no changes applied (use --apply to commit).")
            return 0

        # Apply delete (GeneratedSchedule cascades via FK ondelete=CASCADE)
        deleted = (
            db.query(models.CourseOffering)
            .filter(models.CourseOffering.offering_id.in_(sorted(delete_ids)))
            .delete(synchronize_session=False)
        )
        db.commit()
        print(f"\nDeleted offerings: {int(deleted)}")
        return int(deleted)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--academic-year", type=int)
    parser.add_argument("--semester", type=int, choices=[1, 2])
    parser.add_argument("--department-code", type=str)
    parser.add_argument("--max-offerings-per-year-level", type=int, default=12)
    parser.add_argument("--keep-generic-sections", action="store_true")
    parser.add_argument(
        "--no-merge-generic",
        action="store_true",
        help="Do not attempt to merge generic section IDs (like 'A') into canonical sections; will be handled by deletion/capping.",
    )
    parser.add_argument("--preview-limit", type=int, default=50)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    deleted = prune_offerings(
        academic_year=args.academic_year,
        semester=args.semester,
        department_code=args.department_code,
        max_offerings_per_year_level=int(args.max_offerings_per_year_level),
        drop_generic_sections=not bool(args.keep_generic_sections),
        merge_generic_sections=not bool(args.no_merge_generic),
        apply=bool(args.apply),
        preview_limit=int(args.preview_limit),
    )

    # Don't propagate "number of deletions" as an error exit code.
    # 0 means the script completed successfully.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
