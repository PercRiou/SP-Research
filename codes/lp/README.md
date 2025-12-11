# Linear Programming Implementation for Class Scheduling

## Overview
This folder contains the Linear Programming (LP) implementation for the class scheduling problem using **PuLP** and **CBC** solver.

## Files

- **`data.py`** - Sample input data (courses, professors, rooms, timeslots)
- **`model.py`** - LP model definition and solving logic
- **`main.py`** - Entry point to run the model
- **`constraints/`** - (Future) Hard and soft constraint implementations
- **`output/`** - (Future) Solution outputs

## Current Status

### Simple Model (No Constraints)
- **Decision Variables**: Binary variables $x_{c,p,r,t}$ representing if course $c$ is assigned to professor $p$, room $r$, and timeslot $t$
- **Objective**: Maximize total number of assignments
- **Constraints**: None (just to test the basic setup)

## How to Run

```bash
python main.py
```

## Next Steps

1. Add hard constraints (non-negotiable rules)
2. Add soft constraints (preferences to optimize)
3. Load real data from Excel/database
4. Improve output formatting
