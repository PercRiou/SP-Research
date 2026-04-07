"""Upload run 6 CSV and compare SC1 violations on NULL-professor offerings."""
import subprocess, json, sys

def docker_py(code):
    r = subprocess.run(
        ['docker', 'exec', '-i', 'sp-research-backend', 'python', '-c', code],
        capture_output=True, text=True
    )
    return r.stdout.strip(), r.stderr.strip(), r.returncode

# Step 1: Generate CSV from run 6 schedules directly from DB
def q(sql):
    r = subprocess.run(
        ['docker','exec','sp-research-db','mysql','-uroot','-p@automatedscheduling2024',
         '-D','scheduling_system','-N','-e', sql],
        capture_output=True, text=True
    )
    return r.stdout.strip()

# Get run 6 schedule data
rows = q("""
    SELECT c.course_code, co.section_id, gs.day_of_week, gs.start_time, gs.end_time,
           r.room_code, gs.meeting_type, gs.professor_name_snapshot
    FROM generated_schedules gs
    JOIN course_offerings co ON co.offering_id = gs.offering_id
    JOIN courses c ON c.course_id = co.course_id
    LEFT JOIN rooms r ON r.room_id = gs.room_id
    WHERE gs.solver_run_id = 6
    ORDER BY c.course_code, co.section_id, gs.day_of_week, gs.start_time;
""")

# Write CSV
import csv, io
buf = io.StringIO()
writer = csv.writer(buf)
writer.writerow(['Course Code', 'Section', 'Day', 'Start Time', 'End Time', 'Room', 'Meeting Type', 'Teacher'])
for line in rows.split('\n'):
    if not line.strip():
        continue
    parts = line.split('\t')
    if len(parts) >= 8:
        # Convert "Last, First" snapshot to "First Last"
        teacher = parts[7] if parts[7] != 'NULL' else ''
        if ',' in teacher:
            last, first = teacher.split(',', 1)
            teacher = f"{first.strip()} {last.strip()}"
        writer.writerow([parts[0], parts[1], parts[2], parts[3], parts[4], parts[5], parts[6], teacher])

csv_content = buf.getvalue()
csv_path = 'temp/run6.csv'
with open(csv_path, 'w', newline='') as f:
    f.write(csv_content)

# Count rows
csv_lines = [l for l in csv_content.strip().split('\n') if l.strip()]
print(f"Generated CSV with {len(csv_lines)-1} data rows")

# Check our problem offerings in the CSV
reader = csv.DictReader(csv_content.splitlines())
for r in reader:
    if r['Course Code'] in ('CSDC101', 'MTHE001', 'NSCS101'):
        print(f"  {r['Course Code']} {r['Section']} {r['Day']} {r['Start Time']}: Teacher={r['Teacher']}")

# Step 2: Upload it
upload_script = r'''
import urllib.request, json, sys, os

# Login
data = json.dumps({"username": "admin1", "password": "12345"}).encode()
req = urllib.request.Request("http://localhost:8000/api/auth/login", data=data,
                             headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=10) as resp:
    token = json.loads(resp.read().decode())["access_token"]

# Read CSV from mounted path
csv_path = "/app/temp/run6.csv"
if not os.path.exists(csv_path):
    csv_path = "/app/backend/temp/run6.csv"
if not os.path.exists(csv_path):
    print(f"CSV not found at expected paths")
    sys.exit(1)

with open(csv_path, 'rb') as f:
    csv_data = f.read()

# Upload via multipart
import email.mime.multipart
boundary = "----FormBoundary7MA4YWxkTrZu0gW"
body = (
    f"------FormBoundary7MA4YWxkTrZu0gW\r\n"
    f'Content-Disposition: form-data; name="file"; filename="run6.csv"\r\n'
    f"Content-Type: text/csv\r\n\r\n"
).encode() + csv_data + (
    f"\r\n------FormBoundary7MA4YWxkTrZu0gW\r\n"
    f'Content-Disposition: form-data; name="academic_year"\r\n\r\n2025\r\n'
    f"------FormBoundary7MA4YWxkTrZu0gW\r\n"
    f'Content-Disposition: form-data; name="semester"\r\n\r\n1\r\n'
    f"------FormBoundary7MA4YWxkTrZu0gW--\r\n"
).encode()

upload_req = urllib.request.Request(
    "http://localhost:8000/api/manual-upload/upload",
    data=body,
    headers={
        "Authorization": f"Bearer {token}",
        "Content-Type": f"multipart/form-data; boundary=----FormBoundary7MA4YWxkTrZu0gW"
    },
    method="POST"
)
try:
    with urllib.request.urlopen(upload_req, timeout=120) as resp:
        result = json.loads(resp.read().decode())
        print(json.dumps({"upload_id": result.get("upload_id"), "status": result.get("status", "ok")}, indent=2))
except Exception as e:
    print(f"UPLOAD ERROR: {e}")
    sys.exit(1)
'''

print("\nUploading CSV...")
out, err, rc = docker_py(upload_script)
print(out)
if err:
    print(f"STDERR: {err[:500]}")

# Step 3: Find the new upload ID and compare
import time
time.sleep(2)  # Let processing complete

latest_uid = q("SELECT MAX(upload_id) FROM manual_schedule_uploads;")
print(f"\nLatest upload_id: {latest_uid}")

# Compare SC1 on NULL-professor offerings
print(f"\nUpload {latest_uid} SC1 on NULL-prof offerings:")
print(q(f"""
    SELECT c.course_code, co.section_id, gs.day_of_week, gs.start_time,
           gs.professor_name_snapshot, sv.violation_details
    FROM schedule_violations sv
    JOIN generated_schedules gs ON gs.schedule_id=sv.schedule_id
    JOIN violation_rules vr ON vr.rule_id=sv.rule_id
    JOIN course_offerings co ON co.offering_id=gs.offering_id
    JOIN courses c ON c.course_id=co.course_id
    WHERE gs.upload_id={latest_uid} AND vr.rule_code='SC1' AND co.professor_id IS NULL;
"""))

print(f"\nRun 6 SC1 on NULL-prof offerings:")
print(q("""
    SELECT c.course_code, co.section_id, gs.day_of_week, gs.start_time,
           gs.professor_name_snapshot, sv.violation_details
    FROM schedule_violations sv
    JOIN generated_schedules gs ON gs.schedule_id=sv.schedule_id
    JOIN violation_rules vr ON vr.rule_id=sv.rule_id
    JOIN course_offerings co ON co.offering_id=gs.offering_id
    JOIN courses c ON c.course_id=co.course_id
    WHERE gs.solver_run_id=6 AND vr.rule_code='SC1' AND co.professor_id IS NULL;
"""))

# Overall comparison
print(f"\nRun 6 totals: {q('SELECT total_violations, total_penalty_points FROM solver_runs WHERE solver_run_id=6;')}")
run6_sum = q("""
    SELECT COUNT(*), SUM(vr.penalty_points)
    FROM schedule_violations sv
    JOIN generated_schedules gs ON gs.schedule_id=sv.schedule_id
    JOIN violation_rules vr ON vr.rule_id=sv.rule_id
    WHERE gs.solver_run_id=6;
""")
print(f"Run 6 stored sum: {run6_sum}")

upload_sum = q(f"""
    SELECT COUNT(*), SUM(vr.penalty_points)
    FROM schedule_violations sv
    JOIN generated_schedules gs ON gs.schedule_id=sv.schedule_id
    JOIN violation_rules vr ON vr.rule_id=sv.rule_id
    WHERE gs.upload_id={latest_uid};
""")
print(f"Upload {latest_uid} stored sum: {upload_sum}")

# Per-constraint comparison
print(f"\nRun 6 breakdown:")
print(q("""
    SELECT vr.rule_code, COUNT(*), SUM(vr.penalty_points)
    FROM schedule_violations sv
    JOIN generated_schedules gs ON gs.schedule_id=sv.schedule_id
    JOIN violation_rules vr ON vr.rule_id=sv.rule_id
    WHERE gs.solver_run_id=6
    GROUP BY vr.rule_code ORDER BY vr.rule_code;
"""))

print(f"\nUpload {latest_uid} breakdown:")
print(q(f"""
    SELECT vr.rule_code, COUNT(*), SUM(vr.penalty_points)
    FROM schedule_violations sv
    JOIN generated_schedules gs ON gs.schedule_id=sv.schedule_id
    JOIN violation_rules vr ON vr.rule_id=sv.rule_id
    WHERE gs.upload_id={latest_uid}
    GROUP BY vr.rule_code ORDER BY vr.rule_code;
"""))
