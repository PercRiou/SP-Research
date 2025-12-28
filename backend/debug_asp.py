import sys
import os
# Add current directory to path so we can import app
sys.path.append(os.getcwd())

from app.database import SessionLocal
from app import models
from app.routers.scheduler import _run_asp_solver_from_db

# Set env vars if not set (for local run)
os.environ.setdefault("DB_HOST", "localhost")
os.environ.setdefault("DB_PORT", "3307")
os.environ.setdefault("DB_PASSWORD", "password")

def debug_asp(year, sem):
    db = SessionLocal()
    try:
        print(f"Creating solver run for AY {year} Sem {sem}...")
        solver_run = models.SolverRun(
            academic_year=year,
            semester=sem,
            solver_type="asp",
            status="running"
        )
        db.add(solver_run)
        db.commit()
        db.refresh(solver_run)
        
        print(f"Run ID: {solver_run.solver_run_id}")
        
        # Run solver
        result = _run_asp_solver_from_db(
            db,
            academic_year=year,
            semester=sem,
            solver_run=solver_run,
            time_limit_seconds=1200
        )
        
        print(f"Status: {result.status}")
        if result.status == "failed":
            print("Error Message:")
            print(result.error_message)
        else:
            print("Success!")
            
    except Exception as e:
        print(f"Exception: {e}")
        import traceback
        traceback.print_exc()
    finally:
        db.close()

if __name__ == "__main__":
    debug_asp(2025, 1)
