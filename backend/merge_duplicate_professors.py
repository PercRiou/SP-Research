"""Merge duplicate professor rows that represent the same real person.

Problem pattern in current data:
- Same professor name appears in multiple departments.
- employee_id is prefixed by department (e.g., ECE123... vs CPE123...).

This script canonicalizes employee_id to the numeric suffix and merges rows:
- Repoints course_offerings.professor_id
- Repoints professor_timeslots.professor_id (deduping conflicts on same timeslot)
- Deletes the extra professor rows
- Normalizes the remaining professors.employee_id values

Usage:
  python backend/merge_duplicate_professors.py --dry-run
  python backend/merge_duplicate_professors.py

It uses DB_* env vars via backend/app/database.py.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, List, Tuple

from app.database import get_db_session
from app import models
from app.utils.identity import normalize_employee_id


@dataclass(frozen=True)
class MergeGroup:
    canonical_employee_id: str
    professor_ids: Tuple[int, ...]


def _name_identity_key(p: models.Professor) -> str:
    """A conservative identity key derived from stored name parts.

    Used for CSV-seeded datasets where employee_id may be synthetic and department-scoped.
    """
    first = str(getattr(p, "first_name", "") or "").strip().upper()
    last = str(getattr(p, "last_name", "") or "").strip().upper()
    first_token = (first.split() or [""])[0]
    last_token = (last.split() or [""])[-1]
    key = f"NAME:{last_token}|{first_token}".strip("|")
    return key


def _prof_name(p: models.Professor) -> str:
    return f"{p.first_name} {p.last_name}".strip()


def _choose_canonical_professor_id(db, professor_ids: List[int]) -> int:
    """Pick a canonical professor row to keep.

    Heuristic: keep the professor with the most course offerings; tie-breaker: lowest id.
    """
    counts = {}
    for pid in professor_ids:
        offering_count = db.query(models.CourseOffering).filter(models.CourseOffering.professor_id == pid).count()
        counts[pid] = offering_count

    best = sorted(professor_ids, key=lambda pid: (-counts.get(pid, 0), pid))[0]
    return best


def _merge_one_group(db, canonical_id: int, duplicate_ids: List[int], dry_run: bool) -> Dict[str, int]:
    stats = {
        "offerings_repointed": 0,
        "timeslots_repointed": 0,
        "timeslots_deduped_deleted": 0,
        "professors_deleted": 0,
    }

    # Repoint course_offerings
    for dup_id in duplicate_ids:
        q = db.query(models.CourseOffering).filter(models.CourseOffering.professor_id == dup_id)
        affected = q.count()
        if affected:
            stats["offerings_repointed"] += affected
            if not dry_run:
                q.update({models.CourseOffering.professor_id: canonical_id}, synchronize_session=False)

    # Repoint professor_timeslots; if canonical already has same timeslot_id, delete dup row.
    canonical_timeslot_ids = set(
        ts.timeslot_id
        for ts in db.query(models.ProfessorTimeslot).filter(models.ProfessorTimeslot.professor_id == canonical_id).all()
    )

    for dup_id in duplicate_ids:
        dup_rows = db.query(models.ProfessorTimeslot).filter(models.ProfessorTimeslot.professor_id == dup_id).all()
        for row in dup_rows:
            if row.timeslot_id in canonical_timeslot_ids:
                stats["timeslots_deduped_deleted"] += 1
                if not dry_run:
                    db.delete(row)
            else:
                stats["timeslots_repointed"] += 1
                canonical_timeslot_ids.add(row.timeslot_id)
                if not dry_run:
                    row.professor_id = canonical_id

    # Delete duplicate professor rows
    for dup_id in duplicate_ids:
        prof = db.query(models.Professor).filter(models.Professor.professor_id == dup_id).first()
        if prof is None:
            continue
        stats["professors_deleted"] += 1
        if not dry_run:
            db.delete(prof)

    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description="Merge duplicate professors with dept-prefixed employee_id")
    parser.add_argument("--dry-run", action="store_true", help="Print actions but do not modify the database")
    parser.add_argument(
        "--by-name",
        action="store_true",
        help="Also merge duplicates by normalized (first,last) name key. Useful for CSV-seeded employee_id like CPE_* vs ECE_*.",
    )
    args = parser.parse_args()

    with get_db_session() as db:
        professors = db.query(models.Professor).all()

        groups: Dict[str, List[models.Professor]] = defaultdict(list)
        for p in professors:
            canonical_emp = normalize_employee_id(p.employee_id)
            if canonical_emp:
                groups[f"EMP:{canonical_emp}"].append(p)
                continue

            if args.by_name:
                groups[_name_identity_key(p)].append(p)

        merge_groups = []
        for k, v in groups.items():
            if len(v) <= 1:
                continue
            merge_groups.append(MergeGroup(canonical_employee_id=k, professor_ids=tuple(sorted([p.professor_id for p in v]))))
        merge_groups.sort(key=lambda g: (g.canonical_employee_id, g.professor_ids))

        print(f"Found {len(merge_groups)} duplicate professor groups by canonical employee_id")

        total_stats = defaultdict(int)

        for g in merge_groups:
            profs = [p for p in professors if p.professor_id in set(g.professor_ids)]
            names = sorted({ _prof_name(p) for p in profs })
            depts = sorted({ str(p.department_id) for p in profs })
            raw_ids = sorted({ str(p.employee_id) for p in profs })

            canonical_id = _choose_canonical_professor_id(db, list(g.professor_ids))
            dup_ids = [pid for pid in g.professor_ids if pid != canonical_id]

            print("\n---")
            print(f"Canonical employee_id: {g.canonical_employee_id}")
            print(f"Names: {names}")
            print(f"Departments: {depts}")
            print(f"Raw employee_ids: {raw_ids}")
            print(f"Keeping professor_id={canonical_id}; merging {dup_ids}")

            stats = _merge_one_group(db, canonical_id, dup_ids, dry_run=args.dry_run)
            for k, v in stats.items():
                total_stats[k] += v

            # Ensure deletes/updates are applied before we attempt to normalize employee_id,
            # so UNIQUE constraints won't trip on still-pending duplicate rows.
            if not args.dry_run:
                db.flush()

            # Normalize remaining professor's stored employee_id
            keep_prof = db.query(models.Professor).filter(models.Professor.professor_id == canonical_id).first()
            if keep_prof is not None:
                normalized = normalize_employee_id(keep_prof.employee_id)
                if normalized and keep_prof.employee_id != normalized:
                    print(f"Normalizing professor_id={canonical_id} employee_id {keep_prof.employee_id} -> {normalized}")
                    if not args.dry_run:
                        keep_prof.employee_id = normalized

        if args.dry_run:
            print("\nDRY RUN: no changes were committed")
            return 0

        db.commit()

        print("\nCommitted changes")
        print(dict(total_stats))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
