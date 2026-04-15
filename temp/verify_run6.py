"""Verify run 6 has SC1 violations for NULL-professor offerings."""
import subprocess

def q(sql):
    r = subprocess.run(
        ['docker','exec','sp-research-db','mysql','-uroot','-p@automatedscheduling2024',
         '-D','scheduling_system','-N','-e', sql],
        capture_output=True, text=True
    )
    return r.stdout.strip()

# Run 6: SC1 violations on NULL-professor offerings
print("Run 6 SC1 violations on NULL-professor offerings:")
print(q("""
    SELECT c.course_code, co.section_id, gs.day_of_week, gs.start_time,
           gs.professor_name_snapshot, co.professor_id, sv.violation_details
    FROM schedule_violations sv
    JOIN generated_schedules gs ON gs.schedule_id=sv.schedule_id
    JOIN violation_rules vr ON vr.rule_id=sv.rule_id
    JOIN course_offerings co ON co.offering_id=gs.offering_id
    JOIN courses c ON c.course_id=co.course_id
    WHERE gs.solver_run_id=6 AND vr.rule_code='SC1' AND co.professor_id IS NULL;
"""))

# Compare run 6 totals vs stored violations sum
print()
print("Run 6 header:", q("SELECT total_violations, total_penalty_points FROM solver_runs WHERE solver_run_id=6;"))
print("Run 6 stored sum:", q("""
    SELECT COUNT(*), COALESCE(SUM(vr.penalty_points),0)
    FROM schedule_violations sv
    JOIN generated_schedules gs ON gs.schedule_id=sv.schedule_id
    JOIN violation_rules vr ON vr.rule_id=sv.rule_id
    WHERE gs.solver_run_id=6;
"""))

# Breakdown
print()
print("Run 6 breakdown:")
print(q("""
    SELECT vr.rule_code, COUNT(*), SUM(vr.penalty_points)
    FROM schedule_violations sv
    JOIN generated_schedules gs ON gs.schedule_id=sv.schedule_id
    JOIN violation_rules vr ON vr.rule_id=sv.rule_id
    WHERE gs.solver_run_id=6
    GROUP BY vr.rule_code ORDER BY vr.rule_code;
"""))

# Compare with run 4 (pre-fix, same solver)
print()
print("Run 4 breakdown (pre-fix, for reference):")
print(q("""
    SELECT vr.rule_code, COUNT(*), SUM(vr.penalty_points)
    FROM schedule_violations sv
    JOIN generated_schedules gs ON gs.schedule_id=sv.schedule_id
    JOIN violation_rules vr ON vr.rule_id=sv.rule_id
    WHERE gs.solver_run_id=4
    GROUP BY vr.rule_code ORDER BY vr.rule_code;
"""))
