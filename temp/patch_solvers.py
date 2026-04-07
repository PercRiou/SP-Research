"""Patch ASP solver, LP solver, scheduler.py, and manual_upload.py."""
import os

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'backend'))


def patch_file(rel_path, old, new, label):
    fp = os.path.join(BASE, rel_path)
    with open(fp, 'r', encoding='utf-8') as f:
        content = f.read()
    if new.strip() in content:
        print(f"  {label}: already patched")
        return
    if old not in content:
        print(f"  {label}: ERROR - old text not found!")
        return
    content = content.replace(old, new, 1)
    with open(fp, 'w', encoding='utf-8') as f:
        f.write(content)
    print(f"  {label}: OK")


# 1. ASP solver: replace soft_total_* with recount_run_totals
print("Patching asp_solver.py...")
patch_file(
    os.path.join('app', 'solvers', 'asp_solver.py'),
    """    duration = _time.time() - start
    solver_run.solver_time_seconds = round(duration, 2)
    # Expose soft-only totals in run summaries. Hard violations are surfaced via
    # run status/error and detailed violations endpoints.
    solver_run.total_violations = soft_total_violations
    solver_run.total_penalty_points = soft_total_penalty""",
    """    duration = _time.time() - start
    solver_run.solver_time_seconds = round(duration, 2)
    # Recount from persisted violations so the stored totals match the
    # read-back in get_solver_run_violations (including SC2 multiplier).
    recounted = validator.recount_run_totals(solver_run.solver_run_id)
    solver_run.total_violations = recounted["total_violations"]
    solver_run.total_penalty_points = recounted["total_penalty_points"]""",
    "ASP recount_run_totals",
)

# 2. LP solver: replace running counters with recount_run_totals
print("Patching lp_solver.py...")
patch_file(
    os.path.join('app', 'solvers', 'lp_solver.py'),
    """        duration = _time.time() - start
        solver_run.solver_time_seconds = round(duration, 2)
        solver_run.total_violations = total_violations
        solver_run.total_penalty_points = total_penalty""",
    """        duration = _time.time() - start
        solver_run.solver_time_seconds = round(duration, 2)
        # Recount from persisted violations so the stored totals match the
        # read-back in get_solver_run_violations (including SC2 multiplier).
        recounted = validator.recount_run_totals(solver_run.solver_run_id)
        solver_run.total_violations = recounted["total_violations"]
        solver_run.total_penalty_points = recounted["total_penalty_points"]""",
    "LP recount_run_totals",
)

# 3. scheduler.py inline path: replace running counters with recount_run_totals
print("Patching scheduler.py...")
patch_file(
    os.path.join('app', 'routers', 'scheduler.py'),
    """                    # Update solver run totals
                    solver_run.total_violations = total_violations
                    solver_run.total_penalty_points = total_penalty
                    db.commit()""",
    """                    # Update solver run totals - recount from persisted violations
                    # to include SC2 overflow multiplier consistently.
                    recounted = validator.recount_run_totals(solver_run.solver_run_id)
                    solver_run.total_violations = recounted["total_violations"]
                    solver_run.total_penalty_points = recounted["total_penalty_points"]
                    db.commit()""",
    "scheduler.py recount_run_totals",
)

# 4. manual_upload.py: remove SC2 penalty_points multiplier in _build_persisted_upload_violation_report
print("Patching manual_upload.py (SC2 multiplier removal)...")
patch_file(
    os.path.join('app', 'routers', 'manual_upload.py'),
    """                violation_details = f"{name} total teaching pay units {total_units} exceeds {cap_units}"
                penalty_points *= max(1, overflow_count)
                extra_fields.update({""",
    """                violation_details = f"{name} total teaching pay units {total_units} exceeds {cap_units}"
                # Do NOT multiply penalty_points by overflow_count here.
                # get_solver_run_violations uses base penalty per SC2 violation,
                # so we stay consistent to avoid total mismatches.
                extra_fields.update({""",
    "manual_upload.py SC2 multiplier",
)

print("\nDone!")
