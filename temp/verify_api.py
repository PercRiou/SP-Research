"""Verify get_solver_run_violations API returns consistent totals."""
import subprocess, sys, json

script = r'''
import urllib.request, json

# Login
data = json.dumps({"username": "admin1", "password": "12345"}).encode()
req = urllib.request.Request("http://localhost:8000/api/auth/login", data=data,
                             headers={"Content-Type": "application/json"})
with urllib.request.urlopen(req, timeout=10) as resp:
    token = json.loads(resp.read().decode())["access_token"]

# Get violations for run 4
vreq = urllib.request.Request(
    "http://localhost:8000/api/scheduler/runs/4/violations",
    headers={"Authorization": f"Bearer {token}"}
)
with urllib.request.urlopen(vreq, timeout=30) as vresp:
    result = json.loads(vresp.read().decode())
    top_keys = {k: v for k, v in result.items() if k != 'violations'}
    print("Top-level fields:", json.dumps(top_keys, indent=2, default=str))
    if 'violations' in result and isinstance(result['violations'], list):
        print(f"violations list length: {len(result['violations'])}")
        # Sum penalty_points from violation list
        total_p = sum(int(v.get('penalty_points', 0)) for v in result['violations'])
        print(f"Sum of violation penalty_points: {total_p}")
'''

r = subprocess.run(
    ["docker", "exec", "-i", "sp-research-backend", "python", "-c", script],
    capture_output=True, text=True
)
print(r.stdout.strip())
if r.stderr:
    print("STDERR:", r.stderr[:300], file=sys.stderr)
