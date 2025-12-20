from __future__ import annotations

import sys
from pathlib import Path

# Ensure `backend/app` can be imported as top-level package `app` during tests.
# The backend is typically run with `uvicorn ... --app-dir backend`, which puts
# `backend/` on sys.path. Pytest does not do that automatically.
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
