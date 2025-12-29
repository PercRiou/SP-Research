# ASP Solver Development Tutorial (Clingo)

A comprehensive step-by-step guide to building the Answer Set Programming (ASP) solver for the scheduling system.

**Developer Role:** Dev C — ASP Solver Developer
**Prerequisites:** Python 3.12+, Clingo 5.8+, Backend database with seed data

---

## Table of Contents

1. [Prerequisites and Order of Work](#1-prerequisites-and-order-of-work)
2. [Understanding ASP and Clingo](#2-understanding-asp-and-clingo)
3. [Project Setup](#3-project-setup)
4. [Data Loading from Database](#4-data-loading-from-database)
5. [Fact Generation](#5-fact-generation)
6. [Constraint Modeling](#6-constraint-modeling)
7. [Optimization Objectives](#7-optimization-objectives)
8. [Clingo Execution](#8-clingo-execution)
9. [Result Parsing and Persistence](#9-result-parsing-and-persistence)
10. [Diagnostics and Troubleshooting](#10-diagnostics-and-troubleshooting)
11. [Testing and Verification](#11-testing-and-verification)

---

## 1. Prerequisites and Order of Work

### 1.1 Who Does What First

Before starting ASP solver development, the following must be completed:

| Step | Developer | Task | Status Required |
|------|-----------|------|-----------------|
| 1 | Dev A | Database schema applied | ✅ Complete |
| 2 | Dev A | Seed data created (offerings, rooms, timeslots) | ✅ Complete |
| 3 | Dev A | Violation rules upserted | ✅ Complete |
| 4 | Dev A | Scheduler router ready | ✅ Complete |
| 5 | Dev A | `shared.py` helper functions available | ✅ Complete |

### 1.2 ASP Developer's Build Order

Follow this **exact sequence** to build the ASP solver:

```
Step 1: Environment Setup
    │
    ├── 1.1 Verify Clingo installation
    ├── 1.2 Understand the solver module location
    └── 1.3 Import shared utilities
    │
Step 2: Data Loading
    │
    ├── 2.1 Query offerings for the term
    ├── 2.2 Query rooms and timeslots
    ├── 2.3 Query professor constraints
    └── 2.4 Query course timeslot restrictions
    │
Step 3: Fact Generation
    │
    ├── 3.1 Generate meeting facts
    ├── 3.2 Generate room facts
    ├── 3.3 Generate timeslot facts
    ├── 3.4 Generate constraint facts
    └── 3.5 Generate candidate facts
    │
Step 4: ASP Program Rules
    │
    ├── 4.1 Define choice rules
    ├── 4.2 Define hard constraints
    └── 4.3 Define soft constraints (optimization)
    │
Step 5: Execution and Parsing
    │
    ├── 5.1 Build clingo command
    ├── 5.2 Run clingo subprocess
    ├── 5.3 Parse JSON output
    └── 5.4 Extract assignments
    │
Step 6: Persistence
    │
    ├── 6.1 Insert generated_schedules
    ├── 6.2 Run validator
    ├── 6.3 Insert schedule_violations
    └── 6.4 Update solver_run status
```

---

## 2. Understanding ASP and Clingo

### 2.1 What is Answer Set Programming?

Answer Set Programming (ASP) is a declarative programming paradigm for solving combinatorial search problems. Key concepts:

| Concept | Description | Example |
|---------|-------------|---------|
| **Fact** | A ground atom that is unconditionally true | `room(1,40,0,0,0,1440).` |
| **Rule** | Derives new facts from existing ones | `assign(O,M,T,R) :- choose(O,M,T,R).` |
| **Choice Rule** | Non-deterministically selects atoms | `1 { choose(O,M,R,T) : cand(O,M,R,T) } 1.` |
| **Constraint** | Eliminates invalid answer sets | `:- assign(O1,_,T,R), assign(O2,_,T,R), O1 < O2.` |
| **Weak Constraint** | Adds penalties to guide optimization | `:~ not_preferred(O,T). [10@1,O,T]` |

### 2.2 Clingo Basics

Clingo is the state-of-the-art ASP solver. Key command-line options:

```bash
# Basic usage
clingo program.lp --opt-mode=opt

# JSON output (required for parsing)
clingo program.lp --outf=2

# Time limit (seconds)
clingo program.lp --time-limit=300

# Suppress warnings
clingo program.lp --warn=none

# Show statistics
clingo program.lp --stats=2
```

### 2.3 Our Scheduling Model

The scheduling problem maps to ASP as follows:

```
Entities → Facts
    - Offerings become meeting(O, lecture|lab, P, Students, Section, 0) facts
    - Rooms become room(R, Capacity, IsLab, HasCustodian, CustStart, CustEnd) facts
    - Timeslots become ts(T, "Day", StartMinutes, EndMinutes, Duration) facts

Assignments → Choice Rules
    - For each meeting, choose exactly one room and timeslot

Conflicts → Hard Constraints
    - Room conflicts: no two meetings in same room at same time
    - Professor conflicts: no double-booking of professors
    - Section conflicts: no overlapping classes for same section

Preferences → Soft Constraints
    - Professor preferred timeslots
    - Custodian availability
    - Lecture pairing (MW, TTh patterns)
```

---

## 3. Project Setup

### 3.1 Verify Clingo Installation

**Step 1:** Check if clingo is installed and accessible:

```powershell
# Check clingo version
clingo --version
```

Expected output:
```
clingo version 5.8.0
...
```

**Step 2:** If not installed, install via pip:

```powershell
pip install clingo==5.8.0
```

### 3.2 File Location

The ASP solver is located at:

```
backend/app/solvers/asp_solver.py
```

### 3.3 Imports and Structure

**File:** `backend/app/solvers/asp_solver.py`

**Step 1:** Set up the basic file structure:

```python
"""ASP (clingo) scheduling solver implementation.

This module is intentionally solver-only: it accepts a SQLAlchemy Session and a SolverRun
record and writes results back to the DB. It imports shared helper utilities from
`app.solvers.shared` to avoid importing FastAPI router code (and thus avoid circular imports).
"""

from __future__ import annotations

from datetime import time as dt_time

from sqlalchemy.orm import Session

from app import models
from app.validators import ScheduleValidator

from .shared import (
    _auto_fix_expected_and_split_oversize_offerings,
    _build_adjacent_timeslot_pairs,
    _build_consecutive_triplets,
    _build_overlapping_timeslot_pairs,
    _fmt_meeting_name,
    _query_offerings_for_term,
    _summarize_hard_violations_for_run,
)


def run_asp_solver_from_db(
    db: Session,
    *,
    academic_year: int,
    semester: int,
    solver_run: models.SolverRun,
    time_limit_seconds: int = 60,
) -> models.SolverRun:
    """Main entry point for the ASP solver.
    
    Args:
        db: SQLAlchemy database session
        academic_year: Target academic year (e.g., 2025)
        semester: Target semester (1, 2, or 3)
        solver_run: Pre-created SolverRun record with status='running'
        time_limit_seconds: Maximum solve time
        
    Returns:
        Updated SolverRun record with results or error
    """
    # Implementation follows...
```

---

## 4. Data Loading from Database

### 4.1 Query Offerings for the Term

**Step 1:** Load all offerings that need to be scheduled:

```python
import time as _time
import shutil as _shutil

start = _time.time()

def _abort_if_cancelled() -> bool:
    """Check if the solver run has been cancelled."""
    try:
        fresh = db.query(models.SolverRun.status).filter(
            models.SolverRun.solver_run_id == solver_run.solver_run_id
        ).first()
        if not fresh:
            return False
        if fresh[0] != "running":
            return True
    except Exception:
        return False
    return False

# Check for clingo binary
clingo_exe = _shutil.which("clingo")

if _abort_if_cancelled():
    return solver_run

# Load offerings for the term
offerings = _query_offerings_for_term(
    db, 
    academic_year=academic_year, 
    semester=semester
)

# Auto-fix oversize offerings (split into sections)
created_sections = _auto_fix_expected_and_split_oversize_offerings(
    db, 
    offerings=offerings
)
if created_sections:
    offerings = _query_offerings_for_term(
        db, 
        academic_year=academic_year, 
        semester=semester
    )

# Validate that we have offerings to schedule
if not offerings:
    solver_run.status = "failed"
    solver_run.error_message = "No course offerings found for this academic year/semester"
    db.commit()
    db.refresh(solver_run)
    return solver_run
```

### 4.2 Query Rooms and Timeslots

**Step 2:** Load all available rooms and unblocked timeslots:

```python
if _abort_if_cancelled():
    return solver_run

# Load all rooms
rooms = db.query(models.Room).all()

# Load only unblocked timeslots
timeslots = db.query(models.Timeslot).filter(
    models.Timeslot.is_blocked == False
).all()

if not rooms or not timeslots:
    solver_run.status = "failed"
    solver_run.error_message = "Missing rooms or available timeslots to schedule."
    db.commit()
    db.refresh(solver_run)
    return solver_run
```

### 4.3 Build Timeslot Relationships

**Step 3:** Precompute timeslot overlap/adjacency relationships:

```python
if _abort_if_cancelled():
    return solver_run

# Build overlapping timeslot pairs (for conflict constraints)
overlap_pairs = _build_overlapping_timeslot_pairs(timeslots)

# Build adjacent timeslot pairs (for consecutive block constraints)
adjacent_pairs = _build_adjacent_timeslot_pairs(timeslots)

# Build consecutive triplets (for no-3-consecutive constraints)
triplets = _build_consecutive_triplets(timeslots)
```

### 4.4 Query Constraints

**Step 4:** Load professor timeslot constraints and course timeslot restrictions:

```python
# Get unique course and professor IDs
course_ids = {o.course_id for o in offerings}
professor_ids = {o.professor_id for o in offerings if o.professor_id is not None}

# Load course timeslot restrictions
course_timeslots = db.query(models.CourseTimeslot).filter(
    models.CourseTimeslot.course_id.in_(course_ids)
).all()

# Build course timeslot map: (course_id, meeting_type) -> list[CourseTimeslot]
course_ts_map: dict[tuple[int, str], list[models.CourseTimeslot]] = {}
for row in course_timeslots:
    course_ts_map.setdefault((row.course_id, str(row.meeting_type)), []).append(row)

# Load professor timeslot constraints
prof_ts = db.query(models.ProfessorTimeslot).filter(
    models.ProfessorTimeslot.professor_id.in_(professor_ids)
).all()

# Build constraint sets/maps
forbidden_set = {
    (pt.professor_id, pt.timeslot_id) 
    for pt in prof_ts 
    if pt.constraint_type == "forbidden"
}

fixed_map: dict[int, set[int]] = {}
preferred_map: dict[int, set[int]] = {}

for pt in prof_ts:
    if pt.constraint_type == "preferred":
        preferred_map.setdefault(pt.professor_id, set()).add(pt.timeslot_id)
    elif pt.constraint_type == "fixed":
        fixed_map.setdefault(pt.professor_id, set()).add(pt.timeslot_id)
```

---

## 5. Fact Generation

### 5.1 Generate Meeting Facts

The meeting fact encodes: `meeting(OfferingID, MeetingType, ProfessorKey, Students, SectionKey, 0)`

```python
# Track section names to numeric keys
section_to_key: dict[str, int] = {}
next_section_key = 1

# Store all generated facts
facts: list[str] = []

# Track all meetings that need to be scheduled
meeting_keys: list[tuple[int, str]] = []

# Get base slot duration for lab calculations
base_slot_hours = float(getattr(timeslots[0], "duration_hours", 0) or 1.5) if timeslots else 1.5

for off in offerings:
    if not off.course:
        continue

    # Professor key: use actual ID or generate synthetic ID for unlocked
    prof_key = int(off.professor_id) if off.professor_id is not None else (1_000_000 + int(off.offering_id))

    # Get student count and section
    students = int(getattr(off, "expected_student_count", 0) or 0)
    section_id = str(getattr(off, "section_id", "") or "").strip().upper()
    
    # Assign numeric section key
    if section_id not in section_to_key:
        section_to_key[section_id] = next_section_key
        next_section_key += 1
    section_key = section_to_key[section_id]

    # Get course hours
    lecture_hours = int(getattr(off.course, "lecture_hours", 0) or 0)
    lab_hours = int(getattr(off.course, "lab_hours", 0) or 0)

    # Generate lecture meeting fact
    if lecture_hours > 0:
        meeting_keys.append((off.offering_id, "lecture"))
        facts.append(f"meeting({off.offering_id},lecture,{prof_key},{students},{section_key},0).")

        # Add locked constraints if specified
        if getattr(off, "locked_lecture_room_id", None):
            facts.append(f"locked_room({off.offering_id},lecture,{int(off.locked_lecture_room_id)}).")
        if getattr(off, "locked_lecture_timeslot_id", None):
            facts.append(f"locked_ts({off.offering_id},lecture,{int(off.locked_lecture_timeslot_id)}).")

    # Generate lab meeting fact
    if lab_hours > 0:
        meeting_keys.append((off.offering_id, "lab"))
        facts.append(f"meeting({off.offering_id},lab,{prof_key},{students},{section_key},0).")

        # Calculate how many timeslots the lab needs
        lab_slots = 2 if float(lab_hours) >= (2.0 * float(base_slot_hours) - 1e-6) else 1
        facts.append(f"lab_slots({off.offering_id},{lab_slots}).")

        # Add locked constraints if specified
        if getattr(off, "locked_lab_room_id", None):
            facts.append(f"locked_room({off.offering_id},lab,{int(off.locked_lab_room_id)}).")
        if getattr(off, "locked_lab_timeslot_id", None):
            facts.append(f"locked_ts({off.offering_id},lab,{int(off.locked_lab_timeslot_id)}).")

    # Fallback: if no hours specified, create a single lecture meeting
    if lecture_hours == 0 and lab_hours == 0:
        meeting_keys.append((off.offering_id, "lecture"))
        facts.append(f"meeting({off.offering_id},lecture,{prof_key},{students},{section_key},0).")
```

### 5.2 Generate Course Timeslot Allowed Facts

```python
    # Generate allowed timeslot facts based on course_timeslots table
    for mtype in ("lecture", "lab"):
        ts_rows = course_ts_map.get((off.course_id, mtype), [])
        if not ts_rows:
            continue
        
        # If there are required timeslots, use only those; otherwise use all allowed
        required_ids = {r.timeslot_id for r in ts_rows if r.is_required}
        allowed_ids = required_ids if required_ids else {r.timeslot_id for r in ts_rows}
        
        for ts_id in allowed_ids:
            facts.append(f"allowed_ts({off.offering_id},{mtype},{ts_id}).")
```

### 5.3 Generate Room Facts

```python
for room in rooms:
    has_cust = 1 if room.custodian_id else 0
    cust_st = 0      # Default start: 00:00
    cust_et = 24 * 60  # Default end: 24:00
    
    # Get custodian work hours if assigned
    if room.custodian_id and room.custodian:
        cust_st = int(room.custodian.work_start_time.hour) * 60 + int(room.custodian.work_start_time.minute)
        cust_et = int(room.custodian.work_end_time.hour) * 60 + int(room.custodian.work_end_time.minute)
    
    # room(RoomID, Capacity, IsLab, HasCustodian, CustodianStart, CustodianEnd)
    facts.append(f"room({room.room_id},{int(room.capacity or 0)},{1 if bool(room.is_lab) else 0},{has_cust},{cust_st},{cust_et}).")
```

### 5.4 Generate Timeslot Facts

```python
for ts in timeslots:
    # Convert times to minutes from midnight
    st = int(ts.start_time.hour) * 60 + int(ts.start_time.minute)
    et = int(ts.end_time.hour) * 60 + int(ts.end_time.minute)
    dur = int(round(float(ts.duration_hours) * 60))
    day = str(ts.day_of_week)
    
    # ts(TimeslotID, "DayOfWeek", StartMinutes, EndMinutes, DurationMinutes)
    facts.append(f'ts({ts.timeslot_id},"{day}",{st},{et},{dur}).')
```

### 5.5 Generate Relationship Facts

```python
# Overlap pairs (bidirectional)
for t1_id, t2_id in overlap_pairs:
    facts.append(f"overlap({t1_id},{t2_id}).")
    facts.append(f"overlap({t2_id},{t1_id}).")

# Adjacent pairs (for consecutive constraints)
for t1_id, t2_id in adjacent_pairs:
    facts.append(f"adj({t1_id},{t2_id}).")

# Consecutive triplets (for no-3-consecutive constraints)
for t1_id, t2_id, t3_id in triplets:
    facts.append(f"triple({t1_id},{t2_id},{t3_id}).")

# Professor forbidden timeslots
for prof_id, ts_id in forbidden_set:
    facts.append(f"forbidden({prof_id},{ts_id}).")

# Professor fixed timeslots
for prof_id, fixed_ids in fixed_map.items():
    for ts_id in fixed_ids:
        facts.append(f"fixed({prof_id},{ts_id}).")

# Professor preferred timeslots (for soft constraints)
for prof_id, prefs in preferred_map.items():
    for ts_id in prefs:
        facts.append(f"pref({prof_id},{ts_id}).")
```

### 5.6 Generate Candidate Facts

This is critical for grounding performance. Pre-filter candidates instead of generating all combinations:

```python
all_ts_ids = {ts.timeslot_id for ts in timeslots}
offering_by_id_pre: dict[int, models.CourseOffering] = {o.offering_id: o for o in offerings}

# Precompute day-pair mappings for lecture pairing
pair_start_to_other_day: dict[str, str] = {
    "Monday": "Wednesday",
    "Tuesday": "Thursday",
    "Friday": "Saturday",
}
pair_pattern_by_start_day: dict[str, str] = {
    "Monday": "MW",
    "Tuesday": "TTh",
    "Friday": "FriSat",
}
timeslot_key_to_id: dict[tuple[str, dt_time, dt_time], int] = {
    (str(t.day_of_week), t.start_time, t.end_time): int(t.timeslot_id) for t in timeslots
}

for (off_id, mtype) in meeting_keys:
    off = offering_by_id_pre.get(off_id)
    if not off or not off.course:
        continue

    students = int(getattr(off, "expected_student_count", 0) or 0)
    prof_id = off.professor_id

    # Determine allowed timeslots
    ts_rows = course_ts_map.get((off.course_id, mtype), [])
    if not ts_rows:
        allowed_ts_ids = set(all_ts_ids)
    else:
        required_ids = {int(r.timeslot_id) for r in ts_rows if bool(r.is_required)}
        allowed_ids = {int(r.timeslot_id) for r in ts_rows}
        allowed_ts_ids = required_ids if required_ids else allowed_ids

    # Apply professor fixed constraint
    fixed_allowed = fixed_map.get(prof_id) if prof_id is not None else None
    if fixed_allowed:
        allowed_ts_ids = allowed_ts_ids.intersection(fixed_allowed)

    # Apply locked timeslot constraint
    locked_ts = None
    if mtype == "lecture":
        locked_ts = getattr(off, "locked_lecture_timeslot_id", None)
    elif mtype == "lab":
        locked_ts = getattr(off, "locked_lab_timeslot_id", None)
    if locked_ts:
        allowed_ts_ids = allowed_ts_ids.intersection({int(locked_ts)})

    # Remove forbidden timeslots
    feasible_ts_ids: list[int] = []
    for ts_id in allowed_ts_ids:
        if prof_id is not None and (int(prof_id), int(ts_id)) in forbidden_set:
            continue
        feasible_ts_ids.append(int(ts_id))
    feasible_ts_set = set(feasible_ts_ids)

    # Generate candidate time facts
    for ts_id in feasible_ts_ids:
        facts.append(f"cand_time({off_id},{mtype},{int(ts_id)}).")

    # Generate lecture pairing candidates (MW, TTh patterns)
    if mtype == "lecture":
        for ts_id in feasible_ts_ids:
            ts = next((t for t in timeslots if int(t.timeslot_id) == int(ts_id)), None)
            if not ts:
                continue
            start_day = str(ts.day_of_week)
            other_day = pair_start_to_other_day.get(start_day)
            if not other_day:
                continue
            partner_id = timeslot_key_to_id.get((other_day, ts.start_time, ts.end_time))
            if not partner_id:
                continue
            if int(partner_id) not in feasible_ts_set:
                continue
            patt = pair_pattern_by_start_day[start_day]
            facts.append(f'cand_lect_pair({off_id},{int(ts_id)},{int(partner_id)},"{patt}").')

    # Determine locked room
    locked_room = None
    if mtype == "lecture":
        locked_room = getattr(off, "locked_lecture_room_id", None)
    elif mtype == "lab":
        locked_room = getattr(off, "locked_lab_room_id", None)

    # Generate candidate room facts
    for r in rooms:
        if locked_room and int(r.room_id) != int(locked_room):
            continue
        if mtype == "lab" and not bool(r.is_lab):
            continue
        if students and int(r.capacity or 0) < students:
            continue
        facts.append(f"cand_room({off_id},{mtype},{int(r.room_id)}).")

    # Generate 2-slot lab candidates
    if mtype == "lab":
        try:
            lab_hours = float(getattr(off.course, "lab_hours", 0) or 0)
        except Exception:
            lab_hours = 0.0
        needs_two = bool(lab_hours >= (2.0 * float(base_slot_hours) - 1e-6))
        if needs_two:
            adjacent_next: dict[int, int] = {int(a): int(b) for a, b in adjacent_pairs}
            for t1 in feasible_ts_ids:
                t2 = adjacent_next.get(int(t1))
                if not t2:
                    continue
                if int(t2) not in feasible_ts_set:
                    continue
                facts.append(f"cand_lab2_time({off_id},{int(t1)},{int(t2)}).")
```

---

## 6. Constraint Modeling

### 6.1 Choice Rules (What to Decide)

```python
program_rules = [
    # Check if pairing is possible for lectures
    "pair_possible(O) :- cand_lect_pair(O,_,_,_).",
    
    # Choose exactly one room for each meeting
    "1 { choose_room(O,M,R) : cand_room(O,M,R) } 1 :- meeting(O,M,_,_,_,_).",
    
    # Choose exactly one timeslot pattern for lectures (single or paired)
    "1 { choose_lect_single(O,T) : cand_time(O,lecture,T); "
    "    choose_lect_pair(O,T1,T2,P) : cand_lect_pair(O,T1,T2,P) } 1 "
    ":- meeting(O,lecture,_,_,_,_).",
    
    # Default lab slots to 1 if not specified
    "lab_slots(O,1) :- meeting(O,lab,_,_,_,_), not lab_slots(O,_).",
    
    # Check if 2-slot lab times are available
    "has_lab2_time(O) :- cand_lab2_time(O,_,_).",
    
    # Choose 2-slot lab time if needed and available
    "1 { choose_lab2_time(O,T1,T2) : cand_lab2_time(O,T1,T2) } 1 "
    ":- meeting(O,lab,_,_,_,_), lab_slots(O,2), has_lab2_time(O).",
    
    # Fall back to single slot for 2-slot labs without 2-slot candidates
    "1 { choose_lab_single(O,T) : cand_time(O,lab,T) } 1 "
    ":- meeting(O,lab,_,_,_,_), lab_slots(O,2), not has_lab2_time(O).",
    
    # Single-slot labs
    "1 { choose_lab_single(O,T) : cand_time(O,lab,T) } 1 "
    ":- meeting(O,lab,_,_,_,_), lab_slots(O,1).",
]
```

### 6.2 Assignment Derivation Rules

```python
assignment_rules = [
    # Derive assignments from choices - single lecture
    "assign(O,lecture,T,R) :- choose_room(O,lecture,R), choose_lect_single(O,T).",
    
    # Derive assignments from paired lectures (both days)
    "assign(O,lecture,T1,R) :- choose_room(O,lecture,R), choose_lect_pair(O,T1,T2,_).",
    "assign(O,lecture,T2,R) :- choose_room(O,lecture,R), choose_lect_pair(O,T1,T2,_).",
    
    # Derive assignments from single-slot labs
    "assign(O,lab,T,R) :- choose_room(O,lab,R), choose_lab_single(O,T).",
    
    # Derive assignments from 2-slot labs (both slots)
    "assign(O,lab,T1,R) :- choose_room(O,lab,R), choose_lab2_time(O,T1,T2).",
    "assign(O,lab,T2,R) :- choose_room(O,lab,R), choose_lab2_time(O,T1,T2).",
]
```

### 6.3 Hard Constraints (Must Not Violate)

```python
hard_constraints = [
    # HC2: Room conflict - no two different meetings in same room at same timeslot
    ":- assign(O1,M1,T,R), assign(O2,M2,T,R), O1 < O2.",
    ":- assign(O,M1,T,R), assign(O,M2,T,R), M1 < M2.",
    
    # Room overlap conflict
    ":- assign(O1,M1,T1,R), assign(O2,M2,T2,R), overlap(T1,T2), O1 < O2.",
    ":- assign(O,M1,T1,R), assign(O,M2,T2,R), overlap(T1,T2), M1 < M2.",
    
    # HC3: Professor conflict - no double-booking
    ":- meeting(O1,M1,P,_,_,_), meeting(O2,M2,P,_,_,_), "
    "   assign(O1,M1,T,_), assign(O2,M2,T,_), O1 < O2.",
    ":- meeting(O,M1,P,_,_,_), meeting(O,M2,P,_,_,_), "
    "   assign(O,M1,T,_), assign(O,M2,T,_), M1 < M2.",
    
    # Professor overlap conflict
    ":- meeting(O1,M1,P,_,_,_), meeting(O2,M2,P,_,_,_), "
    "   assign(O1,M1,T1,_), assign(O2,M2,T2,_), overlap(T1,T2), O1 < O2.",
    ":- meeting(O,M1,P,_,_,_), meeting(O,M2,P,_,_,_), "
    "   assign(O,M1,T1,_), assign(O,M2,T2,_), overlap(T1,T2), M1 < M2.",
    
    # HC6: Section conflict - no overlapping classes for same section
    ":- meeting(O1,M1,_,_,S,_), meeting(O2,M2,_,_,S,_), "
    "   assign(O1,M1,T,_), assign(O2,M2,T,_), O1 < O2.",
    ":- meeting(O,M1,_,_,S,_), meeting(O,M2,_,_,S,_), "
    "   assign(O,M1,T,_), assign(O,M2,T,_), M1 < M2.",
    
    # Section overlap conflict
    ":- meeting(O1,M1,_,_,S,_), meeting(O2,M2,_,_,S,_), "
    "   assign(O1,M1,T1,_), assign(O2,M2,T2,_), overlap(T1,T2), O1 < O2.",
    ":- meeting(O,M1,_,_,S,_), meeting(O,M2,_,_,S,_), "
    "   assign(O,M1,T1,_), assign(O,M2,T2,_), overlap(T1,T2), M1 < M2.",
    
    # HC7/HC8: No three consecutive classes
    "prof(P) :- meeting(_,_,P,_,_,_).",
    "sect(S) :- meeting(_,_,_,_,S,_).",
    
    ":- triple(T1,T2,T3), prof(P), "
    "   3 { assign(O,M,T1,_) : meeting(O,M,P,_,_,_); "
    "       assign(O,M,T2,_) : meeting(O,M,P,_,_,_); "
    "       assign(O,M,T3,_) : meeting(O,M,P,_,_,_) }.",
    
    ":- triple(T1,T2,T3), sect(S), "
    "   3 { assign(O,M,T1,_) : meeting(O,M,_,_,S,_); "
    "       assign(O,M,T2,_) : meeting(O,M,_,_,S,_); "
    "       assign(O,M,T3,_) : meeting(O,M,_,_,S,_) }.",
    
    # HC9: No two consecutive labs
    ":- adj(T1,T2), assign(O1,lab,T1,_), assign(O2,lab,T2,_), "
    "   meeting(O1,lab,P,_,_,_), meeting(O2,lab,P,_,_,_), O1 != O2.",
    
    ":- adj(T1,T2), assign(O1,lab,T1,_), assign(O2,lab,T2,_), "
    "   meeting(O1,lab,_,_,S,_), meeting(O2,lab,_,_,S,_), O1 != O2.",
]
```

---

## 7. Optimization Objectives

### 7.1 Soft Constraints

Soft constraints add penalties to non-preferred solutions:

```python
soft_constraints = [
    # SC1: Prefer professor's preferred timeslots (penalty: 10 if not preferred)
    ":~ assign(O,M,T,_), meeting(O,M,P,_,_,_), pref(P,_), not pref(P,T). [10@1,O,M,T]",
    
    # SC3: Custodian availability (penalty: 10 if outside work hours)
    "cust_bad(R,T) :- room(R,_,_,1,CS,CE), ts(T,_,ST,ET,_), ST < CS.",
    "cust_bad(R,T) :- room(R,_,_,1,CS,CE), ts(T,_,ST,ET,_), ET > CE.",
    ":~ assign(_,_,T,R), cust_bad(R,T). [10@1,R,T]",
    
    # Prefer paired lectures over single (penalty: 2 if single when pair possible)
    ":~ choose_lect_single(O,_), pair_possible(O). [2@1,O]",
]
```

### 7.2 Output Declaration

```python
output = [
    "#show assign/4.",
]
```

---

## 8. Clingo Execution

### 8.1 Build the Complete Program

```python
program = "\n".join(
    facts
    + program_rules
    + assignment_rules
    + hard_constraints
    + soft_constraints
    + output
)
```

### 8.2 Execute Clingo

```python
import json as _json
import re as _re
import subprocess as _subprocess
import sys as _sys

if _abort_if_cancelled():
    return solver_run

model_atoms: list[tuple[int, str, int, int]] = []
clingo_stats_summary: str = ""
clingo_result: str = ""

try:
    # Build command arguments
    base_args = [
        "--warn=none",           # Suppress warnings
        "--outf=2",              # JSON output format
        "--opt-mode=opt",        # Optimization mode
        "--stats=2",             # Include detailed statistics
        f"--time-limit={int(time_limit_seconds)}",
        "-",                     # Read program from stdin
    ]
    
    # Use clingo binary if available, otherwise Python module
    cmd = ([clingo_exe] + base_args) if clingo_exe else ([_sys.executable, "-m", "clingo"] + base_args)
    
    # Execute clingo
    completed = _subprocess.run(
        cmd,
        input=program,
        text=True,
        capture_output=True,
        timeout=float(time_limit_seconds) + 30.0,  # Grace period
    )
    
except _subprocess.TimeoutExpired:
    solver_run.status = "failed"
    solver_run.error_message = f"ASP solver exceeded time limit of {int(time_limit_seconds)} seconds"
    db.commit()
    db.refresh(solver_run)
    return solver_run
    
except Exception as e:
    solver_run.status = "failed"
    solver_run.error_message = f"ASP solver execution failed: {e}"
    db.commit()
    db.refresh(solver_run)
    return solver_run
```

### 8.3 Handle Non-Zero Return Codes

```python
if completed.returncode not in (0, None):
    # Clingo returns non-zero for UNSATISFIABLE and other conditions
    # Try to extract stats from JSON output anyway
    try:
        data_nonzero = _json.loads(completed.stdout or "{}")
        # Extract statistics for diagnostics...
    except Exception:
        pass
    
    solver_run.status = "failed"
    solver_run.error_message = f"ASP solver (clingo) exited with code {int(completed.returncode)}"
    db.commit()
    db.refresh(solver_run)
    return solver_run
```

---

## 9. Result Parsing and Persistence

### 9.1 Parse JSON Output

```python
try:
    data = _json.loads(completed.stdout or "{}")
    
    # Extract result status and statistics
    if isinstance(data, dict):
        clingo_result = str(data.get("Result") or "").strip()
        time_obj = data.get("Time") if isinstance(data.get("Time"), dict) else {}
        total_time = time_obj.get("Total")
        solve_time = time_obj.get("Solve")
        
    # Extract answer set (witnesses)
    calls = data.get("Call") or []
    witnesses = []
    if calls and isinstance(calls[0], dict):
        witnesses = calls[0].get("Witnesses") or []
    
    # Parse the last (best) witness
    if witnesses and isinstance(witnesses[-1], dict):
        atoms = witnesses[-1].get("Value") or []
        
        # Match assign(OfferingID, MeetingType, TimeslotID, RoomID) atoms
        pat = _re.compile(r"^assign\((\d+),(lecture|lab),(\d+),(\d+)\)$")
        
        for a in atoms:
            m = pat.match(str(a))
            if not m:
                continue
            model_atoms.append((
                int(m.group(1)),   # offering_id
                str(m.group(2)),   # meeting_type
                int(m.group(3)),   # timeslot_id
                int(m.group(4)),   # room_id
            ))
            
except Exception as e:
    solver_run.status = "failed"
    solver_run.error_message = f"ASP solver produced unparseable output: {e}"
    db.commit()
    db.refresh(solver_run)
    return solver_run
```

### 9.2 Handle No Solution

```python
if not model_atoms:
    solver_run.status = "failed"
    solver_run.error_message = "ASP solver found no valid schedule (UNSATISFIABLE or timeout)"
    db.commit()
    db.refresh(solver_run)
    return solver_run
```

### 9.3 Insert Generated Schedules

```python
# Build lookup maps
timeslot_by_id = {int(t.timeslot_id): t for t in timeslots}
offering_by_id = {int(o.offering_id): o for o in offerings}

schedules_created = []

for off_id, mtype, ts_id, room_id in model_atoms:
    ts = timeslot_by_id.get(ts_id)
    off = offering_by_id.get(off_id)
    
    if not ts or not off:
        continue
    
    schedule = models.GeneratedSchedule(
        offering_id=int(off_id),
        room_id=int(room_id),
        day_of_week=str(ts.day_of_week),
        start_time=ts.start_time,
        end_time=ts.end_time,
        timeslot_id=int(ts_id),
        meeting_type=str(mtype),
        meeting_pattern=None,
        meeting_instance=1,
        schedule_source="automated",
        soft_violation_count=0,
        solver_run_id=solver_run.solver_run_id,
        upload_id=None,
    )
    
    db.add(schedule)
    schedules_created.append(schedule)

db.flush()  # Get schedule IDs
```

### 9.4 Run Validation and Update Status

```python
# Run validator to detect violations
validator = ScheduleValidator(db)
total_violations = 0
total_penalty = 0

for sched in schedules_created:
    violations = validator.validate_and_record(
        schedule_id=sched.schedule_id,
        solver_run_id=solver_run.solver_run_id,
    )
    total_violations += len(violations)
    total_penalty += sum(v.penalty_points for v in violations)
    sched.soft_violation_count = len([v for v in violations if v.constraint_type == "soft"])

# Update solver run status
elapsed = _time.time() - start
solver_run.status = "completed"
solver_run.solver_time_seconds = float(elapsed)
solver_run.total_violations = total_violations
solver_run.total_penalty_points = total_penalty

db.commit()
db.refresh(solver_run)

return solver_run
```

---

## 10. Diagnostics and Troubleshooting

### 10.1 Common Issues

| Issue | Symptom | Solution |
|-------|---------|----------|
| UNSATISFIABLE | No solution found | Check hard constraints, reduce search space |
| Grounding timeout | Solver hangs on grounding | Add candidate facts to limit combinations |
| Memory exhaustion | Out of memory errors | Reduce problem size, add constraints |
| Wrong assignments | Invalid schedules | Check fact generation, verify predicates |

### 10.2 Debugging Tips

**Tip 1:** Write the program to a file for inspection:

```python
with open("debug_asp_program.lp", "w") as f:
    f.write(program)
```

**Tip 2:** Run clingo manually with verbose output:

```bash
clingo debug_asp_program.lp --stats=2 -n 1
```

**Tip 3:** Test with a minimal problem first (few meetings, rooms, timeslots).

### 10.3 Program Size Statistics

Include diagnostics in error messages:

```python
# Count fact types
cand_time_count = sum(1 for f in facts if f.startswith("cand_time("))
cand_room_count = sum(1 for f in facts if f.startswith("cand_room("))
cand_pair_count = sum(1 for f in facts if f.startswith("cand_lect_pair("))

diag_stats = (
    f"meetings={len(meeting_keys)}, rooms={len(rooms)}, timeslots={len(timeslots)}, "
    f"cand_time={cand_time_count}, cand_room={cand_room_count}, cand_lect_pair={cand_pair_count}"
)
```

---

## 11. Testing and Verification

### 11.1 Unit Testing

**File:** `backend/tests/test_asp_solver.py`

```python
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app import models
from app.solvers.asp_solver import run_asp_solver_from_db


@pytest.fixture
def test_db():
    """Create a test database with minimal data."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    
    # Add test data
    dept = models.Department(department_id="TEST", department_code="TEST", department_name="Test Dept")
    session.add(dept)
    
    # Add more test data...
    
    session.commit()
    yield session
    session.close()


def test_asp_solver_empty_offerings(test_db):
    """Test that solver handles empty offerings gracefully."""
    solver_run = models.SolverRun(
        academic_year=2025,
        semester=1,
        solver_type="asp",
        status="running"
    )
    test_db.add(solver_run)
    test_db.commit()
    
    result = run_asp_solver_from_db(
        test_db,
        academic_year=2025,
        semester=1,
        solver_run=solver_run,
        time_limit_seconds=10,
    )
    
    assert result.status == "failed"
    assert "No course offerings" in result.error_message
```

### 11.2 Integration Testing

Run the solver through the API:

```bash
# Start the backend
uvicorn app.main:app --reload

# Trigger a solver run via API
curl -X POST "http://localhost:8000/api/scheduler/runs?academic_year=2025&semester=1&solver_type=asp&time_limit_seconds=60"
```

### 11.3 Verification Checklist

| Test Case | Expected Result |
|-----------|-----------------|
| Empty offerings | Failure with clear message |
| No available rooms | Failure with clear message |
| Minimal valid problem (1 offering) | Schedule generated |
| Conflicting locked constraints | UNSATISFIABLE with diagnostics |
| Large problem (100+ offerings) | Completes within time limit |
| Lab courses | 2-slot blocks scheduled correctly |
| Professor constraints | Fixed/forbidden/preferred respected |
| Section conflicts | No overlapping classes |

---

## Summary

This ASP solver tutorial covered:

1. **Understanding ASP** - Clingo basics, facts, rules, constraints
2. **Data Loading** - Querying offerings, rooms, timeslots, constraints
3. **Fact Generation** - Converting database entities to ASP facts
4. **Constraint Modeling** - Hard constraints (conflicts) and soft constraints (preferences)
5. **Clingo Execution** - Running the solver and handling timeouts
6. **Result Parsing** - Extracting assignments from JSON output
7. **Persistence** - Saving schedules and running validation
8. **Diagnostics** - Troubleshooting common issues

The ASP solver provides a declarative approach to scheduling where constraints are naturally expressed as logic rules.
