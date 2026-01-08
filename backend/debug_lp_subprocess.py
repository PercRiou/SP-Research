import sys
import os
import subprocess
from pathlib import Path

def debug_subprocess():
    print("Testing LP worker subprocess execution...")
    
    # Calculate backend root (assuming this script is in backend/)
    # backend/debug_lp_subprocess.py -> resolve -> parent is backend
    backend_dir = Path(__file__).resolve().parent
    print(f"Backend directory: {backend_dir}")
    
    # Construct command
    # We use valid-ish integers to avoid arg parsing errors
    cmd = [
        sys.executable,
        "-m",
        "app.solvers.lp_worker",
        "99999", # methodically fake run_id
        "2025",
        "1",
        "10"
    ]
    
    print(f"Command: {cmd}")
    
    env = os.environ.copy()
    # Explicitly set DB vars potentially (optional, let's trust inheritance first)
    
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(backend_dir),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True
        )
        
        out, err = proc.communicate(timeout=30)
        
        print(f"Return Code: {proc.returncode}")
        print("--- STDOUT ---")
        print(out)
        print("--- STDERR ---")
        print(err)
        print("--------------")
        
        if proc.returncode != 0:
            print("FAILURE: Subprocess exited with error.")
            if "ModuleNotFoundError" in err:
                print("Potential Cause: Missing dependencies in subprocess.")
            if "ImportError" in err:
                print("Potential Cause: Import issues.")
        else:
            if "SolverRun not found" in err or "SolverRun not found" in out:
                print("SUCCESS: Subprocess started, imports passed, DB connected (likely), but run not found (expected).")
            else:
                print("UNKNOWN: Subprocess exited with 0 but unexpected output.")
                
    except Exception as e:
        print(f"Exception running subprocess: {e}")

if __name__ == "__main__":
    debug_subprocess()
