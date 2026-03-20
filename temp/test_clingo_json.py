"""Test clingo JSON output to understand witness structure on timeout."""
import subprocess, json, sys

# Larger problem that won't solve optimally in 1 second
prog = """
#const n = 30.
{ assign(T, R) : room(R) } = 1 :- task(T).
:- assign(T1, R), assign(T2, R), T1 < T2, conflict(T1, T2).
task(1..n).
room(1..5).
conflict(T1, T2) :- task(T1), task(T2), T1 < T2, |T1 - T2| < 4.
#minimize { 1,T,R : assign(T, R), R > 3 }.
#show assign/2.
"""

result = subprocess.run(
    [sys.executable, "-m", "clingo", "--outf=2", "--opt-mode=opt", "--time-limit=1", "--stats=2", "-"],
    input=prog, capture_output=True, text=True, timeout=10
)
print(f"returncode: {result.returncode}")
print(f"stderr: {result.stderr[:500]}")
try:
    data = json.loads(result.stdout)
    print(f"Result: {data.get('Result')}")
    calls = data.get("Call", [])
    if calls:
        w = calls[0].get("Witnesses", [])
        print(f"Witnesses count: {len(w)}")
        if w:
            print(f"Last witness keys: {list(w[-1].keys())}")
            print(f"Last witness Value (first 5): {w[-1].get('Value', 'NONE')[:5]}")
    print()
    print("JSON keys:", list(data.keys()))
    print("Models:", data.get("Models"))
except Exception as e:
    print(f"JSON parse failed: {e}")
    print(f"stdout (first 1000): {result.stdout[:1000]}")
