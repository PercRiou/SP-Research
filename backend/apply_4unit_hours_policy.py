"""Normalize 4-unit courses to 3 lecture-hours + 3 lab-hours.

Run this after you have a DB running and configured via env vars:
  DB_USER, DB_PASSWORD, DB_HOST, DB_PORT, DB_NAME

Example (PowerShell):
  cd backend
  $env:DB_HOST='localhost'
  $env:DB_PORT='3307'
  $env:DB_USER='root'
  $env:DB_PASSWORD='password'
  $env:DB_NAME='scheduling_system'
  ..\\.venv\\Scripts\\python.exe apply_4unit_hours_policy.py
"""

import os
import sys

# Ensure we can import `app.*` when run from repo root or backend/
sys.path.append(os.getcwd())

from app.database import engine  # noqa: E402

SQL = """
UPDATE courses
SET lecture_hours = 3,
    lab_hours = 3,
    is_lab = 1
WHERE units = 4
  AND (lecture_hours <> 3 OR lab_hours <> 3 OR is_lab <> 1);
"""


def main() -> int:
    try:
        with engine.begin() as conn:
            res = conn.exec_driver_sql(SQL)
            # SQLAlchemy returns rowcount when available
            updated = int(getattr(res, "rowcount", 0) or 0)
        print(f"Updated {updated} course row(s) (units=4 -> 3+3 hours).")
        return 0
    except Exception as e:
        print(f"Failed to apply 4-unit hours policy: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
