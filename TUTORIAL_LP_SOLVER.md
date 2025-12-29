# LP Solver Development Tutorial (PuLP/CBC)

A comprehensive step-by-step guide to building the Linear Programming (LP) solver for the scheduling system.

**Developer Role:** Dev D — LP Solver Developer
**Prerequisites:** Python 3.12+, PuLP 3.3+, Backend database with seed data

---

## Table of Contents

1. [Prerequisites and Order of Work](#1-prerequisites-and-order-of-work)
2. [Understanding Linear Programming](#2-understanding-linear-programming)
3. [Project Setup](#3-project-setup)
4. [Data Loading from Database](#4-data-loading-from-database)
5. [Candidate Generation](#5-candidate-generation)
6. [Model Building](#6-model-building)
7. [Constraint Implementation](#7-constraint-implementation)
8. [Objective Function](#8-objective-function)
9. [Solving and Result Extraction](#9-solving-and-result-extraction)
10. [Persistence and Validation](#10-persistence-and-validation)
11. [Diagnostics and Troubleshooting](#11-diagnostics-and-troubleshooting)
12. [Testing and Verification](#12-testing-and-verification)

---

## 1. Prerequisites and Order of Work

### 1.1 Who Does What First

Before starting LP solver development, the following must be completed:

| Step | Developer | Task | Status Required |
|------|-----------|------|-----------------|
| 1 | Dev A | Database schema applied | ✅ Complete |
| 2 | Dev A | Seed data created (offerings, rooms, timeslots) | ✅ Complete |
| 3 | Dev A | Violation rules upserted | ✅ Complete |
| 4 | Dev A | Scheduler router ready | ✅ Complete |
| 5 | Dev A | `shared.py` helper functions available | ✅ Complete |

### 1.2 LP Developer's Build Order

Follow this **exact sequence** to build the LP solver:

```
Step 1: Environment Setup
    │
    ├── 1.1 Verify PuLP and CBC installation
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
Step 3: Candidate Generation
    │
    ├── 3.1 Build meeting list
    ├── 3.2 Generate (room, timeslot) candidates per meeting
    ├── 3.3 Apply constraint filtering
    └── 3.4 Calculate soft penalties
    │
Step 4: Model Building
    │
    ├── 4.1 Create LP model
    ├── 4.2 Create decision variables (x, y, z)
    └── 4.3 Build variable lookup structures
    │
Step 5: Constraints
    │
    ├── 5.1 Assignment constraints (exactly one assignment per meeting)
    ├── 5.2 Room no-overlap constraints
    ├── 5.3 Professor no-overlap constraints
    ├── 5.4 Section no-overlap constraints
    └── 5.5 Consecutive class constraints
    │
Step 6: Objective Function
    │
    └── 6.1 Minimize soft constraint penalties
    │
Step 7: Solving
    │
    ├── 7.1 Configure solver parameters
    ├── 7.2 Solve the model
    └── 7.3 Handle solve status
    │
Step 8: Persistence
    │
    ├── 8.1 Extract variable values
    ├── 8.2 Insert generated_schedules
    ├── 8.3 Run validator
    └── 8.4 Update solver_run status
```

---

## 2. Understanding Linear Programming

### 2.1 What is Integer Linear Programming?

Integer Linear Programming (ILP) is an optimization technique where:
- **Decision variables** are restricted to integer (often binary 0/1) values
- **Constraints** are linear equations/inequalities
- **Objective function** is linear and minimized or maximized

### 2.2 ILP Scheduling Model Concepts

| Concept | In Scheduling | Example |
|---------|---------------|---------|
| **Binary Variable** | Assignment decision | x[meeting, room, timeslot] = 1 if assigned |
| **Linear Constraint** | Conflict prevention | Sum of assignments to same room/time ≤ 1 |
| **Objective** | Preference optimization | Minimize penalty for non-preferred timeslots |

### 2.3 PuLP and CBC

**PuLP** is a Python library for formulating LP/ILP problems. **CBC** (Coin-or branch and cut) is the default open-source solver.

```python
import pulp as lp

# Create model
model = lp.LpProblem("Scheduling", sense=lp.LpMinimize)

# Create binary variable
x = lp.LpVariable("x_1_2_3", cat=lp.LpBinary)

# Add constraint
model += x <= 1

# Set objective
model += 10 * x

# Solve
model.solve()
```

### 2.4 Our Scheduling Model Variables

We use three types of decision variables:

| Variable Type | Purpose | Pattern |
|--------------|---------|---------|
| **x[o,m,r,t]** | Single timeslot assignment | Lecture single day or 1-slot lab |
| **y[o,m,r,t1,t2]** | Paired lecture assignment | MW, TTh, or FriSat patterns |
| **z[o,m,r,t1,t2]** | 2-slot lab assignment | Adjacent timeslots for 3-hour labs |

---

## 3. Project Setup

### 3.1 Verify PuLP Installation

**Step 1:** Check if PuLP is installed:

```powershell
pip show pulp
```

Expected output:
```
Name: PuLP
Version: 3.3.0
...
```

**Step 2:** If not installed:

```powershell
pip install pulp==3.3.0
```

**Step 3:** Verify CBC solver is available:

```python
import pulp
print(pulp.listSolvers(onlyAvailable=True))
# Should include: ['PULP_CBC_CMD', ...]
```

### 3.2 File Location

The LP solver is located at:

```
backend/app/solvers/lp_solver.py
```

### 3.3 Imports and Structure

**File:** `backend/app/solvers/lp_solver.py`

**Step 1:** Set up the basic file structure:

```python
"""LP (PuLP) scheduling solver implementation.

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


def run_lp_solver_from_db(
    db: Session,
    *,
    academic_year: int,
    semester: int,
    solver_run: models.SolverRun,
    time_limit_seconds: int = 1200,
) -> models.SolverRun:
    """Main entry point for the LP solver.
    
    Args:
        db: SQLAlchemy database session
        academic_year: Target academic year (e.g., 2025)
        semester: Target semester (1, 2, or 3)
        solver_run: Pre-created SolverRun record with status='running'
        time_limit_seconds: Maximum solve time (default 20 minutes)
        
    Returns:
        Updated SolverRun record with results or error
    """
    import time as _time
    import pulp as lp
    
    start = _time.time()
    
    # Implementation follows...
```

---

## 4. Data Loading from Database

### 4.1 Query Offerings for the Term

**Step 1:** Load and preprocess offerings:

```python
# Load offerings for the term
offerings = _query_offerings_for_term(
    db, 
    academic_year=academic_year, 
    semester=semester
)

# Auto-fix oversize offerings (split into multiple sections)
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

# Validate that we have offerings
if not offerings:
    solver_run.status = "failed"
    solver_run.error_message = "No course offerings found for this academic year/semester"
    db.commit()
    db.refresh(solver_run)
    return solver_run
```

### 4.2 Handle Unlocked Professor Assignments

Unlike ASP, the LP model requires each offering to have a professor. Handle unlocked offerings:

```python
# Check for offerings without professor assignment
any_missing_professor = any(o.professor_id is None for o in offerings)

if any_missing_professor:
    all_professors = db.query(models.Professor).all()
    if not all_professors:
        solver_run.status = "failed"
        solver_run.error_message = "No professors found to assign to unlocked offerings."
        db.commit()
        db.refresh(solver_run)
        return solver_run

    for off in offerings:
        if off.professor_id is not None:
            continue
        
        # Fail if locked to professor but none assigned
        if bool(getattr(off, "is_professor_locked", True)):
            solver_run.status = "failed"
            solver_run.error_message = f"{_fmt_meeting_name(off, 'lecture')}: locked to professor but none assigned."
            db.commit()
            db.refresh(solver_run)
            return solver_run

        # Find eligible professors by department
        course_depts = db.query(models.CourseDepartment).filter(
            models.CourseDepartment.course_id == off.course_id
        ).all()
        allowed_dept_ids = {cd.department_id for cd in course_depts}
        
        if allowed_dept_ids:
            candidates = [p for p in all_professors if p.department_id in allowed_dept_ids]
        else:
            candidates = list(all_professors)

        if not candidates:
            solver_run.status = "failed"
            solver_run.error_message = f"{_fmt_meeting_name(off, 'lecture')}: no eligible professors found."
            db.commit()
            db.refresh(solver_run)
            return solver_run

        # Assign deterministically (first by ID)
        candidates.sort(key=lambda p: p.professor_id)
        off.professor_id = candidates[0].professor_id
        db.add(off)

    db.commit()
```

### 4.3 Query Rooms and Timeslots

```python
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

### 4.4 Build Relationship Structures

```python
# Build overlapping timeslot pairs
overlap_pairs = _build_overlapping_timeslot_pairs(timeslots)

# Build adjacent pairs for consecutive constraints
adjacent_pairs = _build_adjacent_timeslot_pairs(timeslots)

# Build triplets for no-3-consecutive constraints
triplets = _build_consecutive_triplets(timeslots)

# Build lookup structures
timeslot_by_id: dict[int, models.Timeslot] = {int(t.timeslot_id): t for t in timeslots}
timeslot_key_to_id: dict[tuple[str, dt_time, dt_time], int] = {
    (str(t.day_of_week), t.start_time, t.end_time): int(t.timeslot_id) 
    for t in timeslots
}
```

### 4.5 Load Constraint Data

```python
# Get unique IDs
course_ids = {o.course_id for o in offerings}
professor_ids = {o.professor_id for o in offerings if o.professor_id is not None}

# Load course timeslot restrictions
course_timeslots = db.query(models.CourseTimeslot).filter(
    models.CourseTimeslot.course_id.in_(course_ids)
).all()

# Build course timeslot map
course_ts_map: dict[tuple[int, str], list[models.CourseTimeslot]] = {}
for row in course_timeslots:
    course_ts_map.setdefault((row.course_id, str(row.meeting_type)), []).append(row)

# Load professor timeslot constraints
prof_ts = db.query(models.ProfessorTimeslot).filter(
    models.ProfessorTimeslot.professor_id.in_(professor_ids)
).all()

# Build constraint maps
forbidden_set = {(pt.professor_id, pt.timeslot_id) for pt in prof_ts if pt.constraint_type == "forbidden"}
fixed_map: dict[int, set[int]] = {}
preferred_map: dict[int, set[int]] = {}

for pt in prof_ts:
    if pt.constraint_type == "preferred":
        preferred_map.setdefault(pt.professor_id, set()).add(pt.timeslot_id)
    elif pt.constraint_type == "fixed":
        fixed_map.setdefault(pt.professor_id, set()).add(pt.timeslot_id)
```

---

## 5. Candidate Generation

### 5.1 Build Meeting List

```python
# meeting_key = (offering_id, meeting_type)
meeting_keys: list[tuple[int, str]] = []
meeting_required_hours: dict[tuple[int, str], float] = {}
meeting_professor: dict[tuple[int, str], int] = {}
meeting_section: dict[tuple[int, str], str] = {}
meeting_locked_room: dict[tuple[int, str], int | None] = {}
meeting_locked_timeslot: dict[tuple[int, str], int | None] = {}

for off in offerings:
    course = off.course
    if not course:
        continue

    prof_id = off.professor_id
    section_id = str(getattr(off, "section_id", "") or "").strip().upper()

    # Lecture meeting (if lecture_hours > 0)
    if int(getattr(course, "lecture_hours", 0) or 0) > 0:
        mk = (off.offering_id, "lecture")
        meeting_keys.append(mk)
        meeting_required_hours[mk] = float(course.lecture_hours)
        meeting_professor[mk] = prof_id
        meeting_section[mk] = section_id

    # Lab meeting (if lab_hours > 0)
    if int(getattr(course, "lab_hours", 0) or 0) > 0:
        mk = (off.offering_id, "lab")
        meeting_keys.append(mk)
        meeting_required_hours[mk] = float(course.lab_hours)
        meeting_professor[mk] = prof_id
        meeting_section[mk] = section_id

    # Fallback: create lecture if no hours specified
    if int(getattr(course, "lecture_hours", 0) or 0) == 0 and int(getattr(course, "lab_hours", 0) or 0) == 0:
        mk = (off.offering_id, "lecture")
        meeting_keys.append(mk)
        meeting_required_hours[mk] = float(getattr(course, "units", 1) or 1)
        meeting_professor[mk] = prof_id
        meeting_section[mk] = section_id

if not meeting_keys:
    solver_run.status = "failed"
    solver_run.error_message = "No schedulable meeting components found."
    db.commit()
    db.refresh(solver_run)
    return solver_run
```

### 5.2 Generate Candidates per Meeting

```python
# candidates[(offering_id, meeting_type)] -> list[(room_id, timeslot_id)]
candidates: dict[tuple[int, str], list[tuple[int, int]]] = {}

# Soft penalties per assignment
penalty_nonpreferred: dict[tuple[int, str, int, int], int] = {}
penalty_custodian: dict[tuple[int, str, int, int], int] = {}

offering_by_id: dict[int, models.CourseOffering] = {o.offering_id: o for o in offerings}

for mk in meeting_keys:
    off_id, meeting_type = mk
    off = offering_by_id.get(off_id)
    if not off or not off.course:
        continue

    prof_id = meeting_professor[mk]
    expected_students = int(getattr(off, "expected_student_count", 0) or 0)

    # Get locked constraints
    locked_room_id = None
    locked_timeslot_id = None
    if meeting_type == "lecture":
        locked_room_id = getattr(off, "locked_lecture_room_id", None)
        locked_timeslot_id = getattr(off, "locked_lecture_timeslot_id", None)
    elif meeting_type == "lab":
        locked_room_id = getattr(off, "locked_lab_room_id", None)
        locked_timeslot_id = getattr(off, "locked_lab_timeslot_id", None)

    meeting_locked_room[mk] = int(locked_room_id) if locked_room_id else None
    meeting_locked_timeslot[mk] = int(locked_timeslot_id) if locked_timeslot_id else None

    # Determine allowed timeslots
    ts_rows = course_ts_map.get((off.course_id, meeting_type), [])
    if not ts_rows:
        allowed_ts_ids = {t.timeslot_id for t in timeslots}
    else:
        required_ids = {int(r.timeslot_id) for r in ts_rows if bool(r.is_required)}
        allowed_ids = {int(r.timeslot_id) for r in ts_rows}
        allowed_ts_ids = required_ids if required_ids else allowed_ids

    # Apply professor fixed constraint
    fixed_allowed = fixed_map.get(prof_id)
    if fixed_allowed:
        allowed_ts_ids = allowed_ts_ids.intersection(fixed_allowed)

    # Apply locked timeslot
    if locked_timeslot_id:
        allowed_ts_ids = allowed_ts_ids.intersection({int(locked_timeslot_id)})

    # Filter rooms by constraints
    room_candidates: list[models.Room] = []
    for room in rooms:
        if locked_room_id and room.room_id != int(locked_room_id):
            continue
        if meeting_type == "lab" and not room.is_lab:
            continue
        if expected_students and room.capacity < expected_students:
            continue
        room_candidates.append(room)

    if not room_candidates:
        solver_run.status = "failed"
        solver_run.error_message = f"No compatible rooms for {_fmt_meeting_name(off, meeting_type)}."
        db.commit()
        db.refresh(solver_run)
        return solver_run

    # Generate valid (room, timeslot) pairs
    pairs: list[tuple[int, int]] = []
    for room in room_candidates:
        for ts in timeslots:
            if ts.timeslot_id not in allowed_ts_ids:
                continue
            if (prof_id, ts.timeslot_id) in forbidden_set:
                continue
                
            pairs.append((room.room_id, ts.timeslot_id))

            # Calculate soft penalties
            preferred = preferred_map.get(prof_id)
            if preferred and ts.timeslot_id not in preferred:
                penalty_nonpreferred[(off_id, meeting_type, room.room_id, ts.timeslot_id)] = 10

            if room.custodian_id and room.custodian:
                if ts.start_time < room.custodian.work_start_time or ts.end_time > room.custodian.work_end_time:
                    penalty_custodian[(off_id, meeting_type, room.room_id, ts.timeslot_id)] = 10

    if not pairs:
        solver_run.status = "failed"
        solver_run.error_message = f"No feasible (room, timeslot) options for {_fmt_meeting_name(off, meeting_type)}."
        db.commit()
        db.refresh(solver_run)
        return solver_run

    candidates[mk] = pairs
```

### 5.3 Generate Paired Lecture Candidates

```python
# Day pairing patterns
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

# pair_candidates[(offering_id, "lecture")] -> list[(room_id, ts1_id, ts2_id, pattern)]
pair_candidates: dict[tuple[int, str], list[tuple[int, int, int, str]]] = {}

for mk, pairs in candidates.items():
    if mk[1] != "lecture":
        continue
    
    pair_set = set(pairs)
    
    for room_id, ts1_id in pairs:
        ts1 = timeslot_by_id.get(int(ts1_id))
        if not ts1:
            continue
        
        start_day = str(ts1.day_of_week)
        other_day = pair_start_to_other_day.get(start_day)
        if not other_day:
            continue
        
        # Find matching timeslot on paired day
        ts2_id = timeslot_key_to_id.get((other_day, ts1.start_time, ts1.end_time))
        if not ts2_id:
            continue
        
        # Check if paired assignment is also valid
        if (int(room_id), int(ts2_id)) not in pair_set:
            continue
        
        pattern = pair_pattern_by_start_day[start_day]
        pair_candidates.setdefault(mk, []).append((int(room_id), int(ts1_id), int(ts2_id), pattern))
```

---

## 6. Model Building

### 6.1 Create the LP Model

```python
import pulp as lp

model = lp.LpProblem("Scheduling_DB_LP", sense=lp.LpMinimize)
```

### 6.2 Create Decision Variables

```python
# x variables: standard single-slot assignments
x: dict[tuple[int, str, int, int], lp.LpVariable] = {}

# y variables: paired lecture assignments (MW, TTh patterns)
y: dict[tuple[int, str, int, int, int], lp.LpVariable] = {}
y_pattern: dict[tuple[int, str, int, int, int], str] = {}

# z variables: 2-slot lab assignments (adjacent timeslots)
z: dict[tuple[int, str, int, int, int], lp.LpVariable] = {}

# Variables grouped by meeting
meeting_x_vars: dict[tuple[int, str], list[lp.LpVariable]] = {}
meeting_y_vars: dict[tuple[int, str], list[lp.LpVariable]] = {}
meeting_z_vars: dict[tuple[int, str], list[lp.LpVariable]] = {}

# Variables indexed by resource conflicts
x_by_room_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
y_by_room_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
z_by_room_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}

x_by_prof_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
y_by_prof_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
z_by_prof_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}

x_by_section_ts: dict[tuple[str, int], list[lp.LpVariable]] = {}
y_by_section_ts: dict[tuple[str, int], list[lp.LpVariable]] = {}
z_by_section_ts: dict[tuple[str, int], list[lp.LpVariable]] = {}

# Lab-specific indexes for consecutive constraint
x_lab_by_prof_ts: dict[tuple[int, int], list[lp.LpVariable]] = {}
x_lab_by_section_ts: dict[tuple[str, int], list[lp.LpVariable]] = {}
```

### 6.3 Determine Which Meetings Need 2-Slot Labs

```python
base_slot_hours = float(getattr(timeslots[0], "duration_hours", 0) or 1.5) if timeslots else 1.5

meeting_needs_consecutive_double: dict[tuple[int, str], bool] = {}

for mk in meeting_keys:
    if mk[1] != "lab":
        meeting_needs_consecutive_double[mk] = False
        continue

    off = offering_by_id.get(int(mk[0]))
    lab_hours = 0.0
    try:
        if off and off.course and getattr(off.course, "lab_hours", None) is not None:
            lab_hours = float(off.course.lab_hours or 0)
    except Exception:
        lab_hours = 0.0

    # Needs 2 slots if lab hours >= 2 * base slot hours
    meeting_needs_consecutive_double[mk] = bool(lab_hours >= (2.0 * float(base_slot_hours) - 1e-6))

adjacent_next: dict[int, int] = {int(a): int(b) for a, b in adjacent_pairs}
```

### 6.4 Create x Variables (Standard Assignments)

```python
for (off_id, mtype), pairs in candidates.items():
    mk = (off_id, mtype)
    prof_id = int(meeting_professor.get(mk) or 0)
    section_id = str(meeting_section.get(mk) or "")
    
    # Skip if this meeting needs 2-slot lab (handled by z variables)
    if meeting_needs_consecutive_double.get(mk, False):
        continue
    
    for room_id, timeslot_id in pairs:
        key = (off_id, mtype, room_id, timeslot_id)
        var = lp.LpVariable(f"x_{off_id}_{mtype}_{room_id}_{timeslot_id}", cat=lp.LpBinary)
        x[key] = var
        
        # Index by meeting
        meeting_x_vars.setdefault(mk, []).append(var)
        
        # Index by room-timeslot
        x_by_room_ts.setdefault((int(room_id), int(timeslot_id)), []).append(var)
        
        # Index by professor-timeslot
        if prof_id:
            x_by_prof_ts.setdefault((prof_id, int(timeslot_id)), []).append(var)
        
        # Index by section-timeslot
        if section_id:
            x_by_section_ts.setdefault((section_id, int(timeslot_id)), []).append(var)
        
        # Lab-specific indexes
        if mtype == "lab":
            if prof_id:
                x_lab_by_prof_ts.setdefault((prof_id, int(timeslot_id)), []).append(var)
            if section_id:
                x_lab_by_section_ts.setdefault((section_id, int(timeslot_id)), []).append(var)
```

### 6.5 Create y Variables (Paired Lectures)

```python
for mk, pcands in pair_candidates.items():
    off_id, mtype = mk
    prof_id = int(meeting_professor.get(mk) or 0)
    section_id = str(meeting_section.get(mk) or "")
    
    for room_id, ts1_id, ts2_id, pattern in pcands:
        key = (off_id, mtype, int(room_id), int(ts1_id), int(ts2_id))
        var = lp.LpVariable(f"y_{off_id}_{mtype}_{room_id}_{ts1_id}_{ts2_id}", cat=lp.LpBinary)
        y[key] = var
        y_pattern[key] = str(pattern)
        
        meeting_y_vars.setdefault(mk, []).append(var)
        
        # Both timeslots are occupied
        y_by_room_ts.setdefault((int(room_id), int(ts1_id)), []).append(var)
        y_by_room_ts.setdefault((int(room_id), int(ts2_id)), []).append(var)
        
        if prof_id:
            y_by_prof_ts.setdefault((prof_id, int(ts1_id)), []).append(var)
            y_by_prof_ts.setdefault((prof_id, int(ts2_id)), []).append(var)
        
        if section_id:
            y_by_section_ts.setdefault((section_id, int(ts1_id)), []).append(var)
            y_by_section_ts.setdefault((section_id, int(ts2_id)), []).append(var)
```

### 6.6 Create z Variables (2-Slot Labs)

```python
for mk in meeting_keys:
    if not meeting_needs_consecutive_double.get(mk, False):
        continue
    
    off_id, mtype = mk
    off = offering_by_id.get(int(off_id))
    if not off:
        continue
    
    prof_id = int(meeting_professor.get(mk) or 0)
    section_id = str(meeting_section.get(mk) or "")
    allowed_pairs = candidates.get(mk, []) or []
    allowed_set = {(int(rid), int(tid)) for rid, tid in allowed_pairs}

    for room_id, ts1_id in list(allowed_set):
        ts2_id = adjacent_next.get(int(ts1_id))
        if not ts2_id:
            continue
        if (int(room_id), int(ts2_id)) not in allowed_set:
            continue
        if prof_id and ((prof_id, int(ts2_id)) in forbidden_set):
            continue
        
        key = (int(off_id), str(mtype), int(room_id), int(ts1_id), int(ts2_id))
        var = lp.LpVariable(f"z_{off_id}_{mtype}_{room_id}_{ts1_id}_{ts2_id}", cat=lp.LpBinary)
        z[key] = var
        
        meeting_z_vars.setdefault(mk, []).append(var)
        
        z_by_room_ts.setdefault((int(room_id), int(ts1_id)), []).append(var)
        z_by_room_ts.setdefault((int(room_id), int(ts2_id)), []).append(var)
        
        if prof_id:
            z_by_prof_ts.setdefault((prof_id, int(ts1_id)), []).append(var)
            z_by_prof_ts.setdefault((prof_id, int(ts2_id)), []).append(var)
        
        if section_id:
            z_by_section_ts.setdefault((section_id, int(ts1_id)), []).append(var)
            z_by_section_ts.setdefault((section_id, int(ts2_id)), []).append(var)
```

---

## 7. Constraint Implementation

### 7.1 Assignment Constraints (Exactly One)

Every meeting must be assigned exactly once:

```python
for mk in meeting_keys:
    vars_for_meeting = (
        (meeting_x_vars.get(mk, []) or []) + 
        (meeting_y_vars.get(mk, []) or []) + 
        (meeting_z_vars.get(mk, []) or [])
    )
    
    if not vars_for_meeting:
        solver_run.status = "failed"
        solver_run.error_message = f"No feasible assignment variables for meeting {mk}."
        db.commit()
        db.refresh(solver_run)
        return solver_run
    
    # Exactly one assignment per meeting
    model += lp.lpSum(vars_for_meeting) == 1
```

### 7.2 Room No-Overlap Constraints

No two meetings in the same room at the same time:

```python
def _dedupe_vars(vars_list: list[lp.LpVariable]) -> list[lp.LpVariable]:
    return list(dict.fromkeys(vars_list))

for room in rooms:
    rid = int(room.room_id)
    
    # Same timeslot constraint
    for ts in timeslots:
        tid = int(ts.timeslot_id)
        vars_for_room_ts = (
            (x_by_room_ts.get((rid, tid), []) or []) + 
            (y_by_room_ts.get((rid, tid), []) or []) + 
            (z_by_room_ts.get((rid, tid), []) or [])
        )
        if vars_for_room_ts:
            model += lp.lpSum(vars_for_room_ts) <= 1
    
    # Overlapping timeslots constraint
    for t1_id, t2_id in overlap_pairs:
        vars_for_room_overlap = (
            (x_by_room_ts.get((rid, int(t1_id)), []) or []) + 
            (x_by_room_ts.get((rid, int(t2_id)), []) or []) +
            (y_by_room_ts.get((rid, int(t1_id)), []) or []) + 
            (y_by_room_ts.get((rid, int(t2_id)), []) or []) +
            (z_by_room_ts.get((rid, int(t1_id)), []) or []) + 
            (z_by_room_ts.get((rid, int(t2_id)), []) or [])
        )
        vars_for_room_overlap = _dedupe_vars(vars_for_room_overlap)
        if vars_for_room_overlap:
            model += lp.lpSum(vars_for_room_overlap) <= 1
```

### 7.3 Professor No-Overlap Constraints

No professor teaches two classes at the same time:

```python
prof_ids = {int(pid) for pid in meeting_professor.values() if pid is not None}

for prof_id in prof_ids:
    # Same timeslot constraint
    for ts in timeslots:
        tid = int(ts.timeslot_id)
        vars_for_prof_ts = (
            (x_by_prof_ts.get((prof_id, tid), []) or []) + 
            (y_by_prof_ts.get((prof_id, tid), []) or []) + 
            (z_by_prof_ts.get((prof_id, tid), []) or [])
        )
        if vars_for_prof_ts:
            model += lp.lpSum(vars_for_prof_ts) <= 1
    
    # Overlapping timeslots constraint
    for t1_id, t2_id in overlap_pairs:
        vars_for_prof_overlap = (
            (x_by_prof_ts.get((prof_id, int(t1_id)), []) or []) + 
            (x_by_prof_ts.get((prof_id, int(t2_id)), []) or []) +
            (y_by_prof_ts.get((prof_id, int(t1_id)), []) or []) + 
            (y_by_prof_ts.get((prof_id, int(t2_id)), []) or []) +
            (z_by_prof_ts.get((prof_id, int(t1_id)), []) or []) + 
            (z_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
        )
        vars_for_prof_overlap = _dedupe_vars(vars_for_prof_overlap)
        if vars_for_prof_overlap:
            model += lp.lpSum(vars_for_prof_overlap) <= 1
```

### 7.4 Section No-Overlap Constraints

No section has overlapping classes:

```python
sections = {str(s) for s in meeting_section.values() if str(s).strip()}

for section_id in sections:
    sid = str(section_id)
    
    for ts in timeslots:
        tid = int(ts.timeslot_id)
        vars_for_section_ts = (
            (x_by_section_ts.get((sid, tid), []) or []) +
            (y_by_section_ts.get((sid, tid), []) or []) +
            (z_by_section_ts.get((sid, tid), []) or [])
        )
        if vars_for_section_ts:
            model += lp.lpSum(vars_for_section_ts) <= 1
    
    for t1_id, t2_id in overlap_pairs:
        vars_for_section_overlap = (
            (x_by_section_ts.get((sid, int(t1_id)), []) or []) + 
            (x_by_section_ts.get((sid, int(t2_id)), []) or []) +
            (y_by_section_ts.get((sid, int(t1_id)), []) or []) + 
            (y_by_section_ts.get((sid, int(t2_id)), []) or []) +
            (z_by_section_ts.get((sid, int(t1_id)), []) or []) + 
            (z_by_section_ts.get((sid, int(t2_id)), []) or [])
        )
        vars_for_section_overlap = _dedupe_vars(vars_for_section_overlap)
        if vars_for_section_overlap:
            model += lp.lpSum(vars_for_section_overlap) <= 1
```

### 7.5 Consecutive Constraints (HC7-HC9)

No three consecutive classes and no consecutive labs:

```python
# HC7/HC8: No 3 consecutive classes for professors
for prof_id in prof_ids:
    for t1_id, t2_id, t3_id in triplets:
        vars_triple = (
            (x_by_prof_ts.get((prof_id, int(t1_id)), []) or []) +
            (x_by_prof_ts.get((prof_id, int(t2_id)), []) or []) +
            (x_by_prof_ts.get((prof_id, int(t3_id)), []) or []) +
            (y_by_prof_ts.get((prof_id, int(t1_id)), []) or []) +
            (y_by_prof_ts.get((prof_id, int(t2_id)), []) or []) +
            (y_by_prof_ts.get((prof_id, int(t3_id)), []) or []) +
            (z_by_prof_ts.get((prof_id, int(t1_id)), []) or []) +
            (z_by_prof_ts.get((prof_id, int(t2_id)), []) or []) +
            (z_by_prof_ts.get((prof_id, int(t3_id)), []) or [])
        )
        vars_triple = _dedupe_vars(vars_triple)
        if len(vars_triple) >= 3:
            model += lp.lpSum(vars_triple) <= 2

# HC9: No consecutive labs for professors
for prof_id in prof_ids:
    for t1_id, t2_id in adjacent_pairs:
        lab_vars = (
            (x_lab_by_prof_ts.get((prof_id, int(t1_id)), []) or []) +
            (x_lab_by_prof_ts.get((prof_id, int(t2_id)), []) or [])
        )
        lab_vars = _dedupe_vars(lab_vars)
        if len(lab_vars) >= 2:
            model += lp.lpSum(lab_vars) <= 1
```

---

## 8. Objective Function

### 8.1 Minimize Soft Constraint Penalties

```python
# Build objective as sum of penalties
penalty_terms = []

# Penalty for non-preferred timeslots (SC1)
for key, penalty in penalty_nonpreferred.items():
    off_id, mtype, room_id, timeslot_id = key
    var = x.get((off_id, mtype, room_id, timeslot_id))
    if var:
        penalty_terms.append(penalty * var)

# Penalty for custodian unavailability (SC3)
for key, penalty in penalty_custodian.items():
    off_id, mtype, room_id, timeslot_id = key
    var = x.get((off_id, mtype, room_id, timeslot_id))
    if var:
        penalty_terms.append(penalty * var)

# Penalty for single lectures when pairing is possible (prefer MW/TTh)
for mk, xcands in meeting_x_vars.items():
    if mk[1] != "lecture":
        continue
    if mk in pair_candidates and pair_candidates[mk]:
        # Penalty of 2 for each single-slot lecture when pairing is available
        for var in xcands:
            penalty_terms.append(2 * var)

# Set objective
model += lp.lpSum(penalty_terms)
```

---

## 9. Solving and Result Extraction

### 9.1 Configure and Run Solver

```python
# Use CBC solver with time limit
solver = lp.PULP_CBC_CMD(
    timeLimit=time_limit_seconds,
    msg=0,  # Suppress output
    options=["maxsol", "1"]  # Stop after first feasible if timeout
)

# Solve the model
status = model.solve(solver)
```

### 9.2 Handle Solve Status

```python
if status in (lp.LpStatusOptimal, lp.LpStatusNotSolved):
    # LpStatusNotSolved with a feasible solution is acceptable (timeout with solution)
    pass
elif status == lp.LpStatusInfeasible:
    solver_run.status = "failed"
    solver_run.error_message = "LP solver found the problem infeasible.\n" + _diagnose_infeasibility()
    db.commit()
    db.refresh(solver_run)
    return solver_run
else:
    solver_run.status = "failed"
    solver_run.error_message = f"LP solver returned status: {lp.LpStatus[status]}"
    db.commit()
    db.refresh(solver_run)
    return solver_run
```

### 9.3 Extract Assignments

```python
assignments: list[tuple[int, str, int, int, str | None]] = []

# Extract x variable assignments
for (off_id, mtype, room_id, ts_id), var in x.items():
    if lp.value(var) is not None and lp.value(var) > 0.5:
        assignments.append((int(off_id), str(mtype), int(room_id), int(ts_id), None))

# Extract y variable assignments (paired lectures)
for (off_id, mtype, room_id, ts1_id, ts2_id), var in y.items():
    if lp.value(var) is not None and lp.value(var) > 0.5:
        pattern = y_pattern.get((off_id, mtype, room_id, ts1_id, ts2_id))
        assignments.append((int(off_id), str(mtype), int(room_id), int(ts1_id), pattern))
        assignments.append((int(off_id), str(mtype), int(room_id), int(ts2_id), pattern))

# Extract z variable assignments (2-slot labs)
for (off_id, mtype, room_id, ts1_id, ts2_id), var in z.items():
    if lp.value(var) is not None and lp.value(var) > 0.5:
        assignments.append((int(off_id), str(mtype), int(room_id), int(ts1_id), None))
        assignments.append((int(off_id), str(mtype), int(room_id), int(ts2_id), None))
```

---

## 10. Persistence and Validation

### 10.1 Insert Generated Schedules

```python
schedules_created = []

for off_id, mtype, room_id, ts_id, pattern in assignments:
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
        meeting_pattern=pattern,
        meeting_instance=1,
        schedule_source="automated",
        soft_violation_count=0,
        solver_run_id=solver_run.solver_run_id,
        upload_id=None,
    )
    
    db.add(schedule)
    schedules_created.append(schedule)

db.flush()
```

### 10.2 Run Validation

```python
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
```

### 10.3 Update Solver Run Status

```python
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

## 11. Diagnostics and Troubleshooting

### 11.1 Common Issues

| Issue | Symptom | Solution |
|-------|---------|----------|
| Infeasible | LP returns infeasible | Check constraint conflicts |
| Timeout | No solution within limit | Increase time limit or reduce problem |
| Wrong room type | Lab in non-lab room | Check room filtering |
| Missing assignments | Some meetings unscheduled | Check candidate generation |

### 11.2 Infeasibility Diagnostics

Implement diagnostic functions to help identify the cause of infeasibility:

```python
def _diagnose_infeasibility() -> str:
    """Generate diagnostic information for infeasible problems."""
    
    lines = ["Infeasibility diagnostics:"]
    
    # Count meetings and candidates
    meeting_count = len(candidates)
    total_pairs = sum(len(v) for v in candidates.values())
    avg_options = (total_pairs / meeting_count) if meeting_count else 0
    
    lines.append(f"- meetings={meeting_count}, total_candidate_pairs={total_pairs}, avg_options={avg_options:.1f}")
    
    # Find most constrained meetings
    constrained = sorted(candidates.items(), key=lambda kv: len(kv[1]))[:5]
    lines.append("Most constrained meetings:")
    for (off_id, mtype), pairs in constrained:
        off = offering_by_id.get(off_id)
        lines.append(f"- {_fmt_meeting_name(off, mtype)}: {len(pairs)} options")
    
    # Check for forced conflicts
    # (Multiple meetings forced to same timeslot for same professor/section)
    forced_ts_meetings = [mk for mk in candidates if len({ts for _, ts in candidates[mk]}) == 1]
    
    lines.append(f"- forced_to_single_timeslot_meetings={len(forced_ts_meetings)}")
    
    return "\n".join(lines)
```

### 11.3 Model Statistics

```python
# Log model statistics
num_vars = len(x) + len(y) + len(z)
num_constraints = len(model.constraints)

print(f"Model: {num_vars} variables, {num_constraints} constraints")
```

---

## 12. Testing and Verification

### 12.1 Unit Testing

**File:** `backend/tests/test_lp_solver.py`

```python
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app import models
from app.solvers.lp_solver import run_lp_solver_from_db


@pytest.fixture
def test_db():
    """Create a test database with minimal data."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    session = Session()
    
    # Add test data...
    
    session.commit()
    yield session
    session.close()


def test_lp_solver_empty_offerings(test_db):
    """Test that solver handles empty offerings gracefully."""
    solver_run = models.SolverRun(
        academic_year=2025,
        semester=1,
        solver_type="lp",
        status="running"
    )
    test_db.add(solver_run)
    test_db.commit()
    
    result = run_lp_solver_from_db(
        test_db,
        academic_year=2025,
        semester=1,
        solver_run=solver_run,
        time_limit_seconds=10,
    )
    
    assert result.status == "failed"
    assert "No course offerings" in result.error_message


def test_lp_solver_minimal_problem(test_db):
    """Test solving a minimal scheduling problem."""
    # Create minimal test data
    # ...
    
    solver_run = models.SolverRun(
        academic_year=2025,
        semester=1,
        solver_type="lp",
        status="running"
    )
    test_db.add(solver_run)
    test_db.commit()
    
    result = run_lp_solver_from_db(
        test_db,
        academic_year=2025,
        semester=1,
        solver_run=solver_run,
        time_limit_seconds=60,
    )
    
    assert result.status == "completed"
```

### 12.2 Integration Testing

```bash
# Start the backend
uvicorn app.main:app --reload

# Trigger a solver run via API
curl -X POST "http://localhost:8000/api/scheduler/runs?academic_year=2025&semester=1&solver_type=lp&time_limit_seconds=300"
```

### 12.3 Verification Checklist

| Test Case | Expected Result |
|-----------|-----------------|
| Empty offerings | Failure with clear message |
| No available rooms | Failure with clear message |
| Minimal valid problem (1 offering) | Schedule generated |
| Infeasible constraints | Infeasible with diagnostics |
| Large problem (100+ offerings) | Completes within time limit |
| Lab courses | 2-slot blocks scheduled correctly |
| Professor constraints | Fixed/forbidden/preferred respected |
| Section conflicts | No overlapping classes |
| MW/TTh patterns | Paired lectures when possible |

### 12.4 Performance Benchmarks

| Problem Size | Expected Time |
|--------------|--------------|
| 10 offerings | < 5 seconds |
| 50 offerings | < 30 seconds |
| 100 offerings | < 2 minutes |
| 200+ offerings | < 10 minutes |

---

## Summary

This LP solver tutorial covered:

1. **Understanding ILP** - Binary variables, linear constraints, objectives
2. **PuLP Basics** - Model creation, variables, constraints, solving
3. **Data Loading** - Querying offerings, rooms, timeslots, constraints
4. **Candidate Generation** - Pre-filtering valid (room, timeslot) pairs
5. **Model Building** - Creating x, y, z variables for different assignment types
6. **Constraints** - Assignment, no-overlap, consecutive class limits
7. **Objective** - Minimizing soft constraint penalties
8. **Solving** - Running CBC, handling status, extracting solutions
9. **Persistence** - Saving schedules and running validation
10. **Diagnostics** - Troubleshooting infeasibility

The LP solver provides a mathematical optimization approach that is often faster than ASP for moderate problem sizes and naturally handles weighted preferences in the objective function.
