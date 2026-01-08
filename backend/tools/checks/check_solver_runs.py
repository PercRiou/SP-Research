import sys
from app.database import SessionLocal
from app import models


def check_solver_runs():
    db = SessionLocal()
    try:
        runs = db.query(models.SolverRun).order_by(models.SolverRun.created_at.desc()).limit(5).all()
        for run in runs:
            print(f"Run ID: {run.solver_run_id}")
            print(f"  Status: {run.status}")
            print(f"  Type: {run.solver_type}")
            print(f"  Error: {(run.error_message or 'None')[:1000]}")
            print()
    finally:
        db.close()


if __name__ == "__main__":
    check_solver_runs()
