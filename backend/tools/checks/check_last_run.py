import sys
import os
from sqlalchemy import desc

# Ensure app is in path
sys.path.append(os.getcwd())

from app.database import SessionLocal
from app import models


def check_last_run():
    db = SessionLocal()
    try:
        run = db.query(models.SolverRun).order_by(desc(models.SolverRun.created_at)).first()
        if run:
            print(f"Run ID: {run.solver_run_id}")
            print(f"Status: {run.status}")
            print("--- Error Message ---")
            print(run.error_message)
            print("---------------------")
        else:
            print("No runs found.")
    except Exception as e:
        print(f"Error checking run: {e}")
    finally:
        db.close()


if __name__ == "__main__":
    check_last_run()
