"""Compare SC5 violations between run 1 and upload 1."""
import subprocess

def q(sql):
    r = subprocess.run(
        ['docker','exec','sp-research-db','mysql','-uroot','-p@automatedscheduling2024',
         '-D','scheduling_system','-N','-e', sql],
        capture_output=True, text=True
    )
    return r.stdout.strip()

# SC5 professors for run 1
print("Run 1 SC5 by professor:")
print(q("""
    SELECT CONCAT(p.first_name,' ',p.last_name) as pname, COUNT(*) as cnt
    FROM schedule_violations sv
    JOIN generated_schedules gs ON gs.schedule_id=sv.schedule_id
    JOIN violation_rules vr ON vr.rule_id=sv.rule_id
    JOIN course_offerings co ON co.offering_id=gs.offering_id
    LEFT JOIN professors p ON p.professor_id=co.professor_id
    WHERE gs.solver_run_id=1 AND vr.rule_code='SC5'
    GROUP BY pname ORDER BY pname;
"""))

print("\nUpload 1 SC5 by professor:")
print(q("""
    SELECT CONCAT(p.first_name,' ',p.last_name) as pname, COUNT(*) as cnt
    FROM schedule_violations sv
    JOIN generated_schedules gs ON gs.schedule_id=sv.schedule_id
    JOIN violation_rules vr ON vr.rule_id=sv.rule_id
    JOIN course_offerings co ON co.offering_id=gs.offering_id
    LEFT JOIN professors p ON p.professor_id=co.professor_id
    WHERE gs.upload_id=1 AND vr.rule_code='SC5'
    GROUP BY pname ORDER BY pname;
"""))
