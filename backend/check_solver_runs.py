"""Compatibility wrapper.

The implementation lives in backend/tools/checks/check_solver_runs.py.
This stub keeps existing commands working:
  python backend/check_solver_runs.py
"""

from __future__ import annotations

from pathlib import Path
import runpy


_TARGET = Path(__file__).resolve().parent / "tools" / "checks" / "check_solver_runs.py"


if __name__ == "__main__":
    runpy.run_path(str(_TARGET), run_name="__main__")
