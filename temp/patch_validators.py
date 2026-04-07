"""Patch validators.py to add recount_run_totals method."""
import os

fp = os.path.join(os.path.dirname(__file__), '..', 'backend', 'app', 'validators.py')
fp = os.path.abspath(fp)
print(f"Patching {fp}")

with open(fp, 'r', encoding='utf-8') as f:
    content = f.read()

if 'def recount_run_totals' in content:
    print("Already patched")
    raise SystemExit(0)

OLD = '''    @staticmethod
    def _env_truthy(name: str) -> bool:
        return (os.getenv(name, "0") or "0").strip().lower() in {"1", "true", "yes", "y", "on"}

    def _treat_hc10_as_preference(self) -> bool:'''

NEW = '''    @staticmethod
    def _env_truthy(name: str) -> bool:
        return (os.getenv(name, "0") or "0").strip().lower() in {"1", "true", "yes", "y", "on"}

    def recount_run_totals(self, solver_run_id: int) -> Dict[str, int]:
        """Recount violations/penalty from persisted ScheduleViolation rows.

        Returns ``{'total_violations': int, 'total_penalty_points': int}``
        consistent with ``get_solver_run_violations``\\'s
        ``overall_total_penalty_points`` so the stored ``solver_runs``
        totals always match the read-back in the violations modal.
        """
        schedules = (
            self.db.query(GeneratedSchedule)
            .filter(GeneratedSchedule.solver_run_id == int(solver_run_id))
            .all()
        )
        if not schedules:
            return {"total_violations": 0, "total_penalty_points": 0}

        schedule_ids = [int(s.schedule_id) for s in schedules]

        rows = (
            self.db.query(ScheduleViolation, ViolationRule)
            .join(ViolationRule, ScheduleViolation.rule_id == ViolationRule.rule_id)
            .filter(ScheduleViolation.schedule_id.in_(schedule_ids))
            .all()
        )
        if not rows:
            return {"total_violations": 0, "total_penalty_points": 0}

        total_violations = 0
        total_penalty = 0
        for sv, rule in rows:
            total_violations += 1
            total_penalty += int(getattr(rule, "penalty_points", 0) or 0)

        return {"total_violations": total_violations, "total_penalty_points": total_penalty}

    def _treat_hc10_as_preference(self) -> bool:'''

if OLD not in content:
    print("ERROR: old text not found in file")
    raise SystemExit(1)

content = content.replace(OLD, NEW, 1)

with open(fp, 'w', encoding='utf-8') as f:
    f.write(content)

print("OK: patched validators.py")
