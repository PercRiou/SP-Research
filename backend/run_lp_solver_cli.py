"""Run the DB-driven LP solver from the command line.

This is primarily for debugging feasibility issues and printing solver diagnostics.

Examples (repo root):
  # Strict
  python backend/run_lp_solver_cli.py --academic-year 2025 --semester 1

  # Relax hard constraints (best-effort schedule + violation summary)
  python backend/run_lp_solver_cli.py --academic-year 2025 --semester 1 --relax

Docker/local MySQL notes:
- If you use docker-compose, host MySQL is typically on localhost:3307.
  Set env vars before running:
    $env:DB_HOST='localhost'; $env:DB_PORT='3307'
"""

from __future__ import annotations

import argparse
import os
import sys

# Allow running this file from repo root by ensuring `backend/` is on sys.path.
_HERE = os.path.dirname(__file__)
_BACKEND_ROOT = os.path.abspath(_HERE)
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from app.database import get_db_session
from app import models
from app.solvers.lp_solver import run_lp_solver_from_db


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--academic-year", type=int, required=True)
    parser.add_argument("--semester", type=int, choices=[1, 2], required=True)
    parser.add_argument("--time-limit-seconds", type=int, default=600)
    parser.add_argument("--relax", action="store_true")
    args = parser.parse_args()

    with get_db_session() as db:
        solver_run = models.SolverRun(
            academic_year=int(args.academic_year),
            semester=int(args.semester),
            solver_type="lp",
            status="running",
        )
        db.add(solver_run)
        db.commit()
        db.refresh(solver_run)

        out = run_lp_solver_from_db(
            db,
            academic_year=int(args.academic_year),
            semester=int(args.semester),
            solver_run=solver_run,
            time_limit_seconds=int(args.time_limit_seconds),
            relax_hard_constraints=bool(args.relax),
        )
        db.refresh(out)

        print(f"solver_run_id={out.solver_run_id} status={out.status}")
        if out.error_message:
            msg = str(out.error_message)
            print("--- message ---")
            # avoid flooding terminal
            print(msg[:4000])
            if len(msg) > 4000:
                print("... (truncated)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
