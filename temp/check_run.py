"""Check a solver run status via MySQL."""
import subprocess, sys

run_id = sys.argv[1] if len(sys.argv) > 1 else "33"
r = subprocess.run(
    ["docker", "exec", "sp-research-db", "mysql", "-uroot", "-p@automatedscheduling2024",
     "-D", "scheduling_system", "-N", "-e",
     f"SELECT solver_run_id, status, total_violations, total_penalty_points, solver_time_seconds FROM solver_runs WHERE solver_run_id={int(run_id)};"],
    capture_output=True, text=True
)
print(r.stdout.strip())
