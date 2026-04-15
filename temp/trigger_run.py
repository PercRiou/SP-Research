"""Trigger a solver run from inside the backend container."""
import subprocess, sys

script = r'''
import urllib.request, json

# Login
data = json.dumps({"username": "admin1", "password": "12345"}).encode()
req = urllib.request.Request("http://localhost:8000/api/auth/login", data=data,
                             headers={"Content-Type": "application/json"})
try:
    with urllib.request.urlopen(req, timeout=10) as resp:
        result = json.loads(resp.read().decode())
        token = result["access_token"]
        print(f"Logged in, token starts: {token[:20]}...")
except Exception as e:
    print(f"LOGIN ERROR: {e}")
    raise SystemExit(1)

# Trigger LP run
run_req = urllib.request.Request(
    "http://localhost:8000/api/scheduler/runs?academic_year=2025&semester=1&solver_type=asp&time_limit_seconds=120",
    data=b"",
    headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    method="POST"
)
try:
    with urllib.request.urlopen(run_req, timeout=30) as run_resp:
        print("Run response:", run_resp.read().decode())
except Exception as e:
    print(f"RUN ERROR: {e}")
    raise SystemExit(1)
'''

r = subprocess.run(
    ["docker", "exec", "-i", "sp-research-backend", "python", "-c", script],
    capture_output=True, text=True
)
print(r.stdout)
if r.stderr:
    print("STDERR:", r.stderr[:500], file=sys.stderr)
sys.exit(r.returncode)
