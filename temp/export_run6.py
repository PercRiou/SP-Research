"""Export run 6 CSV, upload it, and compare violations."""
import subprocess, sys, json, os, csv, tempfile

def q(sql):
    r = subprocess.run(
        ['docker','exec','sp-research-db','mysql','-uroot','-p@automatedscheduling2024',
         '-D','scheduling_system','-N','-e', sql],
        capture_output=True, text=True
    )
    return r.stdout.strip()

def q_tab(sql):
    """Return rows as list of tuples."""
    raw = q(sql)
    if not raw:
        return []
    return [tuple(line.split('\t')) for line in raw.split('\n') if line.strip()]

# Export run 6 schedules as CSV (same format the system exports)
script = r'''
import urllib.request, json, csv, sys

# Login
data = json.dumps({"username": "admin1", "password": "12345"}).encode()
req = urllib.request.Request("http://localhost:8000/api/auth/login", data=data,
                             headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=10) as resp:
    token = json.loads(resp.read().decode())["access_token"]

# Download CSV export for run 6
export_req = urllib.request.Request(
    "http://localhost:8000/api/scheduler/runs/6/export",
    headers={"Authorization": f"Bearer {token}"}
)
with urllib.request.urlopen(export_req, timeout=30) as resp:
    sys.stdout.buffer.write(resp.read())
'''

r = subprocess.run(
    ['docker', 'exec', '-i', 'sp-research-backend', 'python', '-c', script],
    capture_output=True
)
if r.returncode != 0:
    print(f"Export failed: {r.stderr.decode()[:500]}")
    sys.exit(1)

csv_data = r.stdout
# Save to temp file
csv_path = os.path.join('temp', 'run6_export.csv')
with open(csv_path, 'wb') as f:
    f.write(csv_data)
print(f"Exported {len(csv_data)} bytes to {csv_path}")

# Check the CSV rows for our problem offerings
reader = csv.DictReader(csv_data.decode().splitlines())
rows = list(reader)
print(f"CSV has {len(rows)} rows")
print(f"Columns: {rows[0].keys() if rows else 'none'}")

# Find CSDC101 and MTHE001
for r in rows:
    code = r.get('course_code', '') or r.get('Course Code', '')
    section = r.get('section_id', '') or r.get('Section', '')
    if 'CSDC101' in code or 'MTHE001' in code:
        teacher = r.get('teacher', '') or r.get('Teacher', '') or r.get('professor_name', '')
        print(f"  {code} {section}: teacher={teacher}")
