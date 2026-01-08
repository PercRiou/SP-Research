import argparse
import time

import requests

BASE = "http://localhost:8000/api"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--academic-year", type=int, default=2025)
    parser.add_argument("--semester", type=int, default=1)
    parser.add_argument("--limit", type=int, default=5, help="time limit seconds")
    args = parser.parse_args()

    params = {
        "academic_year": args.academic_year,
        "semester": args.semester,
        "solver_type": "lp",
        "time_limit_seconds": int(args.limit),
    }
    print("Triggering LP run with 5s limit...")
    r = requests.post(f"{BASE}/scheduler/runs", params=params, timeout=30)
    r.raise_for_status()
    run = r.json()
    run_id = run["solver_run_id"]
    print("run_id", run_id)

    start = time.time()
    for _ in range(max(10, int(args.limit) + 60)):
        rr = requests.get(f"{BASE}/scheduler/runs/{run_id}", timeout=10)
        rr.raise_for_status()
        data = rr.json()
        status = data["status"]
        elapsed = time.time() - start
        print(f"  t={elapsed:0.1f}s status={status}")
        if status in ("completed", "failed", "cancelled"):
            keys = [
                "solver_run_id",
                "status",
                "solver_time_seconds",
                "total_penalty_points",
                "total_violations",
                "error_message",
            ]
            print("Final:", {k: data.get(k) for k in keys})
            return
        time.sleep(1.0)

    print("Still running; time limit not being honored.")


if __name__ == "__main__":
    main()
