import sys
import os
sys.path.append(os.getcwd())

from app.database import SessionLocal
from app import models
from app.routers.scheduler import _run_lp_solver_from_db

os.environ.setdefault("DB_HOST", "localhost")
os.environ.setdefault("DB_PORT", "3307")
os.environ.setdefault("DB_PASSWORD", "password")

def test_lp_solver(year, sem):
    db = SessionLocal()
    try:
        print(f"Creating solver run for AY {year} Sem {sem} (LP solver)...")
        solver_run = models.SolverRun(
            academic_year=year,
            semester=sem,
            solver_type="lp",
            status="running"
        )
        db.add(solver_run)
        db.commit()
        db.refresh(solver_run)
        
        print(f"Run ID: {solver_run.solver_run_id}")
        
        result = _run_lp_solver_from_db(
            db,
            academic_year=year,
            semester=sem,
            solver_run=solver_run,
            time_limit_seconds=300  # 5 minutes
        )
        
        print(f"Status: {result.status}")
        print(f"Time: {result.solver_time_seconds} seconds")
        if result.status == "failed":
            print("Error Message:")
            print(result.error_message[:2000] if result.error_message else "None")
        else:
            print("Success!")
            print(f"Violations: {result.total_violations}")
            print(f"Penalty: {result.total_penalty_points}")
            
    except Exception as e:
        print(f"Exception: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()

if __name__ == "__main__":
    test_lp_solver(2025, 1)
