"""Purge term-specific scheduling data (offerings + generated outputs) from the database.

Use when the solver/diagnostics still reflect old course_offerings after you edited CSVs or
updated offerings manually, because seed scripts are upsert-only and do not delete removed rows.

Default behavior is safe-ish:
- Deletes GENERATED/DERIVED data for the term: schedule_violations, generated_schedules,
  unmatched_solver_entries, solver_runs
- Deletes course_offerings for the term
- Does NOT delete manual uploads/schedules unless --include-manual is provided

Examples:
  python backend/purge_term_data.py --academic-year 2025 --semester 1
  python backend/purge_term_data.py --academic-year 2025 --semester 1 --dry-run

Docker:
  docker compose exec backend python purge_term_data.py --academic-year 2025 --semester 1
"""

from __future__ import annotations

import argparse

from app.database import get_db_session
from app import models


def purge_term(*, academic_year: int, semester: int, include_manual: bool, dry_run: bool) -> int:
    with get_db_session() as db:
        # Identify affected objects first (so we can report counts and delete in FK-safe order)
        offering_ids = [
            int(row[0])
            for row in (
                db.query(models.CourseOffering.offering_id)
                .filter(
                    models.CourseOffering.academic_year == academic_year,
                    models.CourseOffering.semester == semester,
                )
                .all()
            )
        ]

        run_ids = [
            int(row[0])
            for row in (
                db.query(models.SolverRun.solver_run_id)
                .filter(
                    models.SolverRun.academic_year == academic_year,
                    models.SolverRun.semester == semester,
                )
                .all()
            )
        ]

        schedule_ids = []
        if offering_ids:
            schedule_ids = [
                int(row[0])
                for row in (
                    db.query(models.GeneratedSchedule.schedule_id)
                    .filter(models.GeneratedSchedule.offering_id.in_(offering_ids))
                    .all()
                )
            ]

        # Manual uploads for the term (optional)
        upload_ids = []
        if include_manual:
            upload_ids = [
                int(row[0])
                for row in (
                    db.query(models.ManualScheduleUpload.upload_id)
                    .filter(
                        models.ManualScheduleUpload.academic_year == academic_year,
                        models.ManualScheduleUpload.semester == semester,
                    )
                    .all()
                )
            ]

        print(f"Term purge target: AY={academic_year}, Sem={semester}")
        print(f"Found course_offerings: {len(offering_ids)}")
        print(f"Found solver_runs: {len(run_ids)}")
        print(f"Found generated_schedules: {len(schedule_ids)}")
        if include_manual:
            print(f"Found manual_uploads: {len(upload_ids)}")

        if dry_run:
            print("DRY RUN: no changes will be applied")
            return 0

        # 1) Delete schedule violations for affected schedules
        if schedule_ids:
            db.query(models.ScheduleViolation).filter(models.ScheduleViolation.schedule_id.in_(schedule_ids)).delete(
                synchronize_session=False
            )

        # 2) Delete unmatched solver entries + solver runs for the term
        if run_ids:
            db.query(models.UnmatchedSolverEntry).filter(models.UnmatchedSolverEntry.solver_run_id.in_(run_ids)).delete(
                synchronize_session=False
            )

        # 3) Delete generated schedules for offerings (covers automated + manual schedules tied to offerings)
        if offering_ids:
            db.query(models.GeneratedSchedule).filter(models.GeneratedSchedule.offering_id.in_(offering_ids)).delete(
                synchronize_session=False
            )

        # 4) Optionally delete manual uploads + their schedules (upload_id FK)
        if include_manual and upload_ids:
            # Manual schedules were already deleted above if they had offering_id; also delete by upload_id.
            db.query(models.GeneratedSchedule).filter(models.GeneratedSchedule.upload_id.in_(upload_ids)).delete(
                synchronize_session=False
            )
            db.query(models.ManualScheduleUpload).filter(models.ManualScheduleUpload.upload_id.in_(upload_ids)).delete(
                synchronize_session=False
            )

        # 5) Delete solver runs last
        if run_ids:
            db.query(models.SolverRun).filter(models.SolverRun.solver_run_id.in_(run_ids)).delete(synchronize_session=False)

        # 6) Finally delete course offerings for the term
        if offering_ids:
            db.query(models.CourseOffering).filter(models.CourseOffering.offering_id.in_(offering_ids)).delete(
                synchronize_session=False
            )

        db.commit()
        print("Term purge committed.")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Purge term-specific offerings and solver outputs")
    parser.add_argument("--academic-year", type=int, required=True)
    parser.add_argument("--semester", type=int, required=True)
    parser.add_argument("--include-manual", action="store_true", help="Also delete manual uploads for the term")
    parser.add_argument("--dry-run", action="store_true")

    args = parser.parse_args()

    if args.semester not in (1, 2):
        raise SystemExit("semester must be 1 or 2")

    return purge_term(
        academic_year=int(args.academic_year),
        semester=int(args.semester),
        include_manual=bool(args.include_manual),
        dry_run=bool(args.dry_run),
    )


if __name__ == "__main__":
    raise SystemExit(main())
