import os, sys
os.environ.setdefault('DATABASE_URL', 'mysql+pymysql://root:@automatedscheduling2024@db:3306/scheduling_system')
sys.path.insert(0, '/app/backend')
from app.database import SessionLocal
from app import models
from app.validators import ScheduleValidator

db = SessionLocal()
v = ScheduleValidator(db)
results = v.validate_run_constraints(1)

sc2_mult_total = 0
for r in results:
    if r.get('rule_code') == 'SC2':
        oc = r.get('sc2_overflow_count', 1)
        pen = 15 * oc
        sc2_mult_total += pen
        print('SC2: {} overflow_count={} penalty={}'.format(r.get('message',''), oc, pen))

print('SC2 multiplied total: {}'.format(sc2_mult_total))
print('SC2 stored total (4x15): 60')
print('SC2 gap: {}'.format(sc2_mult_total - 60))

# Also compute per-entry soft totals from DB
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

per_entry_soft_pen = 0
per_entry_soft_cnt = 0
for sv, rule in rows:
    if str(rule.constraint_type).lower() == 'soft':
        per_entry_soft_pen += int(rule.penalty_points or 0)
        per_entry_soft_cnt += 1

print('')
print('Per-entry stored soft: count={} penalty={}'.format(per_entry_soft_cnt, per_entry_soft_pen))

# What the ASP solver would have computed: stored soft + multiplied SC2 for run-level
# But SC2 is counted ONCE in per-entry stored soft (already included), so the
# expected total is: (per_entry_soft - 60) + sc2_mult_total
# Actually no - SC2 comes from run_level, not per-entry. Let me check.

sc2_in_stored = sum(1 for sv, rule in rows if str(rule.rule_code or '').upper() == 'SC2')
sc2_pen_in_stored = sum(int(rule.penalty_points or 0) for sv, rule in rows if str(rule.rule_code or '').upper() == 'SC2')
print('SC2 in stored violations: count={} penalty={}'.format(sc2_in_stored, sc2_pen_in_stored))

non_sc2_soft_pen = per_entry_soft_pen - sc2_pen_in_stored
print('Non-SC2 soft penalty (stored): {}'.format(non_sc2_soft_pen))
print('Expected solver total_penalty = non_sc2_soft + sc2_multiplied = {} + {} = {}'.format(
    non_sc2_soft_pen, sc2_mult_total, non_sc2_soft_pen + sc2_mult_total))
print('Actual solver_runs.total_penalty_points = 3915')

db.close()
