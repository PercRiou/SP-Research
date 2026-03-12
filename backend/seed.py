"""Unified database seeding entrypoint.

This repo seeds from the curriculum CSVs in the repo root folder:
    cpe_ece_department/CPE DATA.csv
    cpe_ece_department/ECE DATA.csv

Usage (repo root):
    python backend/seed.py final --purge-all --academic-year 2025 --section-id A

DB connection uses the same env vars as the backend:
    DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME
"""

from __future__ import annotations

import argparse
import sys

from pathlib import Path


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="seed", description="Unified seeding entrypoint")
    sub = parser.add_subparsers(dest="dataset", required=True)

    p_final = sub.add_parser("final", help="Seed from curriculum CSV files")
    p_final.add_argument(
        "--csv-dir",
        default=None,
        help="Path to CSV folder (default: repo_root/cpe_ece_department)",
    )
    p_final.add_argument(
        "--purge-all",
        action="store_true",
        help="Purge ALL tables before seeding (destructive)",
    )
    p_final.add_argument(
        "--academic-year",
        type=int,
        default=2025,
        help="Academic year to seed offerings for (default: 2025)",
    )
    p_final.add_argument(
        "--section-id",
        default="A",
        help="Section ID to seed offerings for (default: A)",
    )
    p_final.add_argument(
        "--prof-data",
        default=None,
        help="Path to Prof Data.csv (default: <csv-dir>/Prof Data.csv)",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.dataset == "final":
        if bool(getattr(args, "purge_all", False)):
            # Works from both:
            # - repo root: python backend/seed.py ... (sys.path includes backend/)
            # - backend/:  python seed.py ...        (sys.path includes backend/)
            from tools.purge_database import purge_all

            purge_all(yes=True, schema=None, exclude=[])

        from app.database import SessionLocal
        from seed_from_csv import seed_from_csv

        repo_root = Path(__file__).resolve().parents[1]
        csv_dir = Path(args.csv_dir) if args.csv_dir else (repo_root / "cpe_ece_department")
        prof_data_csv = Path(args.prof_data) if args.prof_data else (csv_dir / "Prof Data.csv")

        db = SessionLocal()
        try:
            seed_from_csv(
                db=db,
                csv_dir=csv_dir,
                academic_year=int(args.academic_year),
                section_id=str(args.section_id),
                prof_data_csv=prof_data_csv,
            )
            db.commit()
        finally:
            db.close()
        return 0

    parser.error(f"Unknown dataset: {args.dataset}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
