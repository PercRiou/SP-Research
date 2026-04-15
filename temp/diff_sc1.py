"""Find SC1 violations that exist in upload but not in solver run (or vice versa)."""
import subprocess, sys, json

def q(sql):
    r = subprocess.run(
        ['docker','exec','sp-research-db','mysql','-uroot','-p@automatedscheduling2024',
         '-D','scheduling_system','-N','-e', sql],
        capture_output=True, text=True
    )
    return r.stdout.strip()

# Run 4 SC1 violations - get schedule details
run_sc1 = q("""
    SELECT sv.violation_id, gs.schedule_id, co.course_id,
           c.course_code, co.section_id, gs.day_of_week, gs.start_time, gs.end_time,
           p.employee_id, CONCAT(p.first_name,' ',p.last_name) as prof_name,
           sv.violation_details
    FROM schedule_violations sv
    JOIN generated_schedules gs ON gs.schedule_id = sv.schedule_id
    JOIN violation_rules vr ON vr.rule_id = sv.rule_id
    JOIN course_offerings co ON co.offering_id = gs.offering_id
    JOIN courses c ON c.course_id = co.course_id
    LEFT JOIN professors p ON p.professor_id = co.professor_id
    WHERE gs.solver_run_id = 4 AND vr.rule_code = 'SC1'
    ORDER BY prof_name, c.course_code, gs.day_of_week, gs.start_time;
""")

# Upload 3 SC1 violations - same structure
upload_sc1 = q("""
    SELECT sv.violation_id, gs.schedule_id, co.course_id,
           c.course_code, co.section_id, gs.day_of_week, gs.start_time, gs.end_time,
           p.employee_id, CONCAT(p.first_name,' ',p.last_name) as prof_name,
           sv.violation_details
    FROM schedule_violations sv
    JOIN generated_schedules gs ON gs.schedule_id = sv.schedule_id
    JOIN violation_rules vr ON vr.rule_id = sv.rule_id
    JOIN course_offerings co ON co.offering_id = gs.offering_id
    JOIN courses c ON c.course_id = co.course_id
    LEFT JOIN professors p ON p.professor_id = co.professor_id
    WHERE gs.upload_id = 3 AND vr.rule_code = 'SC1'
    ORDER BY prof_name, c.course_code, gs.day_of_week, gs.start_time;
""")

# Parse into sets of (prof_name, course_code, section, day, start, end) for comparison
def parse_rows(text):
    rows = []
    for line in text.split('\n'):
        if not line.strip():
            continue
        parts = line.split('\t')
        if len(parts) >= 10:
            rows.append({
                'vid': parts[0],
                'sid': parts[1],
                'course_code': parts[3],
                'section': parts[4],
                'day': parts[5],
                'start': parts[6],
                'end': parts[7],
                'prof': parts[9],
                'details': parts[10] if len(parts) > 10 else '',
            })
    return rows

run_rows = parse_rows(run_sc1)
upload_rows = parse_rows(upload_sc1)

# Key = (prof, course_code, section, day, start, end)
def make_key(r):
    return (r['prof'], r['course_code'], r['section'], r['day'], r['start'], r['end'])

run_keys = {}
for r in run_rows:
    k = make_key(r)
    run_keys[k] = r

upload_keys = {}
for r in upload_rows:
    k = make_key(r)
    upload_keys[k] = r

# Find differences
only_upload = set(upload_keys.keys()) - set(run_keys.keys())
only_run = set(run_keys.keys()) - set(upload_keys.keys())

print(f"Run 4 SC1 count: {len(run_rows)}")
print(f"Upload 3 SC1 count: {len(upload_rows)}")
print(f"Only in upload (not in run): {len(only_upload)}")
print(f"Only in run (not in upload): {len(only_run)}")

if only_upload:
    print("\n=== SC1 violations ONLY in upload 3 (not in run 4) ===")
    for k in sorted(only_upload):
        r = upload_keys[k]
        print(f"  {r['prof']} | {r['course_code']} {r['section']} | {r['day']} {r['start']}-{r['end']}")
        print(f"    details: {r['details'][:150]}")

if only_run:
    print("\n=== SC1 violations ONLY in run 4 (not in upload 3) ===")
    for k in sorted(only_run):
        r = run_keys[k]
        print(f"  {r['prof']} | {r['course_code']} {r['section']} | {r['day']} {r['start']}-{r['end']}")
        print(f"    details: {r['details'][:150]}")
