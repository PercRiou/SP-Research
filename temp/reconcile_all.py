"""Full reconciliation: for each upload, find SC1/SC5 violations on NULL-professor offerings."""
import subprocess

def q(sql):
    r = subprocess.run(
        ['docker','exec','sp-research-db','mysql','-uroot','-p@automatedscheduling2024',
         '-D','scheduling_system','-N','-e', sql],
        capture_output=True, text=True
    )
    return r.stdout.strip()

pairs = [
    (1, "run 1.csv", 1),
    (2, "run 2.csv", 2),
    (3, "run 4.csv", 4),
    (6, "run 5.csv", 5),
]

for uid, fname, rid in pairs:
    print(f"=== Upload {uid} ({fname}) vs Run {rid} ===")
    
    # SC1 on NULL-professor offerings in upload
    extra_upload_sc1 = q(f"""
        SELECT c.course_code, co.section_id, gs.day_of_week, gs.start_time,
               gs.professor_name_snapshot, sv.violation_details
        FROM schedule_violations sv
        JOIN generated_schedules gs ON gs.schedule_id=sv.schedule_id
        JOIN violation_rules vr ON vr.rule_id=sv.rule_id
        JOIN course_offerings co ON co.offering_id=gs.offering_id
        JOIN courses c ON c.course_id=co.course_id
        WHERE gs.upload_id={uid} AND vr.rule_code='SC1' AND co.professor_id IS NULL;
    """)
    
    extra_run_sc1 = q(f"""
        SELECT c.course_code, co.section_id, gs.day_of_week, gs.start_time,
               gs.professor_name_snapshot, sv.violation_details
        FROM schedule_violations sv
        JOIN generated_schedules gs ON gs.schedule_id=sv.schedule_id
        JOIN violation_rules vr ON vr.rule_id=sv.rule_id
        JOIN course_offerings co ON co.offering_id=gs.offering_id
        JOIN courses c ON c.course_id=co.course_id
        WHERE gs.solver_run_id={rid} AND vr.rule_code='SC1' AND co.professor_id IS NULL;
    """)
    
    # SC5 on NULL-professor
    extra_upload_sc5 = q(f"""
        SELECT c.course_code, co.section_id, gs.day_of_week, gs.start_time,
               gs.professor_name_snapshot, sv.violation_details
        FROM schedule_violations sv
        JOIN generated_schedules gs ON gs.schedule_id=sv.schedule_id
        JOIN violation_rules vr ON vr.rule_id=sv.rule_id
        JOIN course_offerings co ON co.offering_id=gs.offering_id
        JOIN courses c ON c.course_id=co.course_id
        WHERE gs.upload_id={uid} AND vr.rule_code='SC5' AND co.professor_id IS NULL;
    """)
    
    extra_run_sc5 = q(f"""
        SELECT c.course_code, co.section_id, gs.day_of_week, gs.start_time,
               gs.professor_name_snapshot, sv.violation_details
        FROM schedule_violations sv
        JOIN generated_schedules gs ON gs.schedule_id=sv.schedule_id
        JOIN violation_rules vr ON vr.rule_id=sv.rule_id
        JOIN course_offerings co ON co.offering_id=gs.offering_id
        JOIN courses c ON c.course_id=co.course_id
        WHERE gs.solver_run_id={rid} AND vr.rule_code='SC5' AND co.professor_id IS NULL;
    """)
    
    u_sc1 = len([x for x in extra_upload_sc1.split('\n') if x.strip()]) if extra_upload_sc1 else 0
    r_sc1 = len([x for x in extra_run_sc1.split('\n') if x.strip()]) if extra_run_sc1 else 0
    u_sc5 = len([x for x in extra_upload_sc5.split('\n') if x.strip()]) if extra_upload_sc5 else 0
    r_sc5 = len([x for x in extra_run_sc5.split('\n') if x.strip()]) if extra_run_sc5 else 0
    
    print(f"  NULL-prof SC1: upload={u_sc1}, run={r_sc1}")
    if extra_upload_sc1:
        for line in extra_upload_sc1.split('\n'):
            if line.strip():
                print(f"    upload: {line}")
    if extra_run_sc1:
        for line in extra_run_sc1.split('\n'):
            if line.strip():
                print(f"    run:    {line}")
    
    print(f"  NULL-prof SC5: upload={u_sc5}, run={r_sc5}")
    if extra_upload_sc5:
        for line in extra_upload_sc5.split('\n'):
            if line.strip():
                print(f"    upload: {line}")
    if extra_run_sc5:
        for line in extra_run_sc5.split('\n'):
            if line.strip():
                print(f"    run:    {line}")
    print()
