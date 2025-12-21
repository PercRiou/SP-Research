"""
Formatter and runner for ASP scheduling output
Runs Clingo on an LP file, parses the assign/4 atoms and writes JSON/CSV outputs.
"""

import os
import re
import json
import csv
import subprocess
import sys
from datetime import datetime
from typing import Dict, List, Tuple, Optional

ASSIGN_RE = re.compile(r"assign\(\"(?P<course>C[^\"]+)\",\s*\"(?P<prof>P[^\"]+)\",\s*\"(?P<room>R[^\"]+)\",\s*\"(?P<ts>T[^\"]+)\"\)")
PROF_UNITS_RE = re.compile(r"prof_total_units\(\"(?P<prof>P[^\"]+)\",\s*(?P<units>\d+)\)")

# Clingo statistics patterns
TIME_RE = re.compile(r"Time\s*:\s*([\d.]+)s")
MODELS_RE = re.compile(r"Models\s*:\s*(\d+)")
SATISFIABLE_RE = re.compile(r"(SATISFIABLE|UNSATISFIABLE|OPTIMUM FOUND)")

# Facts extractors from the LP file
COURSE_INFO_RE = re.compile(r"course_info\(\"(?P<id>[^\"]+)\",\s*\"(?P<name>[^\"]+)\",\s*(?P<units>\d+),\s*\d+,\s*(?P<students>\d+),\s*\d+,\s*\"(?P<rtype>[^\"]+)\"\)\.")
PROF_INFO_RE = re.compile(r"professor_info\(\"(?P<id>[^\"]+)\",\s*\"(?P<name>[^\"]+)\",\s*\d+,\s*\d+\)\.")
ROOM_INFO_RE = re.compile(r"room_info\(\"(?P<id>[^\"]+)\",\s*\"(?P<name>[^\"]+)\",\s*(?P<cap>\d+),\s*\d+,\s*\"(?P<rtype>[^\"]+)\"\)\.")
TS_INFO_RE = re.compile(r"timeslot_info\(\"(?P<id>[^\"]+)\",\s*\"(?P<day>[^\"]+)\",\s*\"(?P<start>[^\"]+)\",\s*\"(?P<end>[^\"]+)\"\)\.")


def _canonical_day_token(value: str) -> str:
    """Convert solver day tokens into the required canonical format.

    Required output tokens: mw, tth, frisat.
    """
    v = str(value or "").strip()
    if not v:
        return ""
    key = v.lower().replace(" ", "")
    if key in {"mw", "m-w", "monwed", "mon/wed"}:
        return "mw"
    if key in {"tth", "t-th", "tth", "tueth", "tue/thu", "tuethu"}:
        return "tth"
    if key in {"frisat", "fri-sat", "fri/sat", "fris", "fsat", "fsa", "frisat."}:
        return "frisat"
    # Legacy single-day labels from some LPs: treat as FriSat per project requirement.
    if key in {"fri", "sat"}:
        return "frisat"
    return key


def _read_file(path: str) -> str:
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _extract_metadata(lp_text: str) -> Tuple[Dict, Dict, Dict, Dict]:
    courses, profs, rooms, slots = {}, {}, {}, {}

    for m in COURSE_INFO_RE.finditer(lp_text):
        d = m.groupdict()
        courses[d["id"]] = {
            "id": d["id"],
            "name": d["name"],
            "units": int(d["units"]),
            "students": int(d["students"]),
            "room_type": d["rtype"],
        }
    for m in PROF_INFO_RE.finditer(lp_text):
        d = m.groupdict()
        profs[d["id"]] = {"id": d["id"], "name": d["name"]}
    for m in ROOM_INFO_RE.finditer(lp_text):
        d = m.groupdict()
        rooms[d["id"]] = {"id": d["id"], "name": d["name"], "capacity": int(d["cap"]), "room_type": d["rtype"]}
    for m in TS_INFO_RE.finditer(lp_text):
        d = m.groupdict()
        slots[d["id"]] = {
            "id": d["id"],
            "day": _canonical_day_token(d["day"]),
            "start": d["start"],
            "end": d["end"],
        }
    return courses, profs, rooms, slots


def _run_clingo(lp_file: str) -> Optional[Tuple[str, int]]:
    def _combine(res: subprocess.CompletedProcess) -> str:
        return ((res.stdout or "") + ("\n" + res.stderr if res.stderr else "")).strip()

    # Request all models; optimization will return optimum last. Using 0 for all.
    try:
        res = subprocess.run(
            [sys.executable, "-m", "clingo", lp_file, "0"],
            capture_output=True,
            text=True,
            check=False,
        )
        out = _combine(res)
        # If module invocation worked (or at least ran), return it.
        if res.returncode == 0 or (out and "No module named" not in out):
            return (out, res.returncode)
    except Exception as e:
        # Fall through to binary attempt.
        out = f"Failed to invoke clingo via python module: {e}"

    # Fallback: try a standalone `clingo` binary on PATH.
    try:
        res2 = subprocess.run(["clingo", lp_file, "0"], capture_output=True, text=True, check=False)
        return (_combine(res2), res2.returncode)
    except Exception as e:
        return (f"Failed to invoke clingo (module or binary): {out}; binary error: {e}", 1)


def _parse_solver_stats(output_text: str) -> Dict:
    """Parse solver statistics from clingo output"""
    stats = {
        "solver_time": None,
        "models_found": 0,
        "satisfiable": None,
        "status": "UNKNOWN"
    }
    
    # Extract time
    time_match = TIME_RE.search(output_text)
    if time_match:
        stats["solver_time"] = float(time_match.group(1))
    
    # Extract models count
    models_match = MODELS_RE.search(output_text)
    if models_match:
        stats["models_found"] = int(models_match.group(1))
    
    # Extract satisfiability
    sat_match = SATISFIABLE_RE.search(output_text)
    if sat_match:
        status = sat_match.group(1)
        stats["status"] = status
        if status == "UNSATISFIABLE":
            stats["satisfiable"] = False
        elif status in ("SATISFIABLE", "OPTIMUM FOUND"):
            stats["satisfiable"] = True
    
    return stats


def _parse_solution(output_text: str) -> Tuple[List[Dict], Dict]:
    # Find the last line starting with "Answer:" followed by atom line
    lines = output_text.splitlines()
    atoms_line = None
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].strip().startswith("Answer") and i + 1 < len(lines):
            atoms_line = lines[i + 1].strip()
            break
    if not atoms_line:
        return [], {}

    assignments: List[Dict] = []
    prof_units: Dict[str, int] = {}

    for m in ASSIGN_RE.finditer(atoms_line):
        d = m.groupdict()
        assignments.append({
            "course": d["course"],
            "prof": d["prof"],
            "room": d["room"],
            "timeslot": d["ts"],
        })
    for m in PROF_UNITS_RE.finditer(atoms_line):
        d = m.groupdict()
        prof_units[d["prof"]] = int(d["units"])

    return assignments, prof_units


def _build_schedule(assignments: List[Dict], courses: Dict, profs: Dict, rooms: Dict, slots: Dict) -> List[Dict]:
    schedule = []
    for a in assignments:
        c = courses.get(a["course"], {"name": a["course"], "units": None, "students": None})
        p = profs.get(a["prof"], {"name": a["prof"]})
        r = rooms.get(a["room"], {"name": a["room"]})
        t = slots.get(a["timeslot"], {"day": a["timeslot"], "start": "", "end": ""})
        
        # Determine course type (Lab or Lecture)
        room_type = c.get("room_type", "regular")
        course_type = "Lab" if room_type in ["lab", "electronics", "computer"] else "Lecture"
        
        schedule.append({
            "course_id": a["course"],
            "course_name": c.get("name"),
            "units": c.get("units"),
            "section": c.get("section", "1"),  # Default to section 1
            "professor": p.get("name"),
            "room": r.get("name"),
            "semester": c.get("semester", "1st Semester"),  # Default semester
            "day": t.get("day"),
            "start_time": t.get("start"),
            "end_time": t.get("end"),
            "type": course_type,
            "source": "automated",  # All generated schedules are automated
        })
    return schedule


def _ensure_output_dir(base_dir: str) -> str:
    out_dir = os.path.join(base_dir, "output")
    os.makedirs(out_dir, exist_ok=True)
    return out_dir


def run_scheduling_asp(lp_file: str, output_format: str = "both") -> Tuple[Optional[object], Optional[str], Optional[str]]:
    """Run the ASP solver and write outputs.

    Returns (formatter_ref, json_path, csv_path). formatter_ref is a dummy for compatibility.
    """
    base_dir = os.path.dirname(lp_file)
    out_dir = _ensure_output_dir(base_dir)

    lp_text = _read_file(lp_file)
    courses, profs, rooms, slots = _extract_metadata(lp_text)

    clingo_result = _run_clingo(lp_file)
    if not clingo_result:
        return None, None, None
    
    clingo_out, return_code = clingo_result
    solver_stats = _parse_solver_stats(clingo_out)
    
    # Check if unsatisfiable
    if solver_stats["status"] == "UNSATISFIABLE":
        print(f"\nUNSATISFIABLE: No valid schedule found.")
        print(f"Solver time: {solver_stats['solver_time']}s")
        print("\nThis means the hard constraints cannot all be satisfied simultaneously.")
        return None, None, None

    assignments, prof_units = _parse_solution(clingo_out)
    if not assignments:
        return None, None, None

    schedule = _build_schedule(assignments, courses, profs, rooms, slots)

    # Build JSON structure
    meta = {
        "generated_at": datetime.utcnow().isoformat(),
        "solver": "Clingo (ASP)",
        "total_courses": len({a["course"] for a in assignments}),
        "total_professors": len(profs),
        "objective": "minimize soft constraint violations",
        "solver_time_seconds": solver_stats["solver_time"],
        "models_found": solver_stats["models_found"],
        "status": solver_stats["status"],
        "satisfiable": solver_stats["satisfiable"],
    }
    professor_workload = {pid: {"units": u, "name": profs.get(pid, {}).get("name", pid)} for pid, u in prof_units.items()}
    json_obj = {"metadata": meta, "schedule": schedule, "professor_workload": professor_workload}

    json_path = None
    csv_path = None

    if output_format in ("json", "both"):
        json_path = os.path.join(out_dir, "schedule_output.json")
        with open(json_path, "w", encoding="utf-8") as jf:
            json.dump(json_obj, jf, indent=2)

    if output_format in ("csv", "both"):
        csv_path = os.path.join(out_dir, "schedule.csv")
        with open(csv_path, "w", encoding="utf-8", newline="") as cf:
            writer = csv.DictWriter(cf, fieldnames=[
                "course_id", "course_name", "units", "section",
                "professor", "room", "semester", "day",
                "start_time", "end_time", "type", "source",
            ])
            writer.writeheader()
            for row in schedule:
                writer.writerow(row)

    # Return a simple object to indicate success
    return object(), json_path, csv_path


if __name__ == "__main__":
    # Allow quick manual run
    here = os.path.dirname(os.path.abspath(__file__))
    lp = os.path.join(here, "scheduling.lp")
    formatter, jpath, cpath = run_scheduling_asp(lp, output_format="both")
    if formatter is None:
        print("Scheduling failed")
    else:
        print("JSON:", jpath)
        print("CSV:", cpath)
