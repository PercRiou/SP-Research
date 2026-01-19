"""Trigger a solver run via the backend HTTP API.

Examples:
  .\.venv\Scripts\python.exe backend\tools\trigger_solver_run.py --year 2025 --semester 1 --solver lp

By default this talks to the dockerized backend at http://127.0.0.1:8000.
"""

from __future__ import annotations

import argparse
import json
import urllib.parse
import urllib.request


def main() -> int:
    parser = argparse.ArgumentParser(description="Trigger a solver run via /api/scheduler/runs")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--semester", type=int, required=True)
    parser.add_argument("--solver", default="lp", choices=["lp", "asp"])
    parser.add_argument("--time-limit-seconds", type=int, default=600)
    args = parser.parse_args()

    qs = urllib.parse.urlencode(
        {
            "academic_year": args.year,
            "semester": args.semester,
            "solver_type": args.solver,
            "time_limit_seconds": args.time_limit_seconds,
        }
    )
    url = f"{args.base_url.rstrip('/')}/api/scheduler/runs?{qs}"

    req = urllib.request.Request(url, method="POST")
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read().decode("utf-8")

    try:
        payload = json.loads(raw)
    except Exception:
        payload = {"raw": raw}

    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
