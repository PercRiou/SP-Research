"""Check SC2 overflow multiplier for solver run 1."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'backend'))
os.environ['DATABASE_URL'] = 'mysql+pymysql://root:@automatedscheduling2024@localhost:3307/scheduling_system'

from app.database import SessionLocal
from app import models
from app.validators import ScheduleValidator

db = SessionLocal()
v = ScheduleValidator(db)
results = v.validate_run_constraints(1)

sc2_total_penalty = 0
for r in results:
    if r.get('rule_code') == 'SC2':
        oc = r.get('sc2_overflow_count', 1)
        pen = 15 * oc
        sc2_total_penalty += pen
        print(f"  {r['message']}  overflow_count={oc}  penalty={pen}")

print(f"\nSC2 total penalty (multiplied): {sc2_total_penalty}")
print(f"SC2 total penalty (stored, 4 x 15): {4 * 15}")
print(f"Gap: {sc2_total_penalty - 4 * 15}")

# Full soft total
soft_penalty = 0
soft_count = 0
for r in results:
    rc = r.get('rule_code', '')
    oc = r.get('sc2_overflow_count', 1) if rc == 'SC2' else 1
    rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rc).first()
    if not rule:
        continue
    pen = int(rule.penalty_points or 0) * oc
    soft_penalty += pen
    soft_count += 1

# Also per-entry violations
scheds = db.query(models.GeneratedSchedule).filter(
    models.GeneratedSchedule.solver_run_id == 1
).all()
sched_ids = [s.schedule_id for s in scheds]

rows = (
    db.query(models.ScheduleViolation, models.ViolationRule)
    .join(models.ViolationRule, models.ScheduleViolation.rule_id == models.ViolationRule.rule_id)
    .filter(models.ScheduleViolation.schedule_id.in_(sched_ids))
    .all()
)

per_entry_soft_penalty = 0
per_entry_soft_count = 0
for sv, rule in rows:
    if str(rule.constraint_type).lower() == 'soft':
        per_entry_soft_penalty += int(rule.penalty_points or 0)
        per_entry_soft_count += 1

print(f"\nPer-entry soft violations: count={per_entry_soft_count}, penalty={per_entry_soft_penalty}")
print(f"Run-level violations:     count={soft_count}, penalty (multiplied)={soft_penalty}")
print(f"Expected solver_run.total_penalty_points = {per_entry_soft_penalty + soft_penalty}")
print(f"Stored solver_run.total_penalty_points   = 3915")

db.close()
