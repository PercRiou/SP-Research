# Automatic Scheduling System - Answer Set Programming

A comprehensive Answer Set Programming (ASP) solution for automatic course scheduling that handles room assignments, time slot allocation, and instructor scheduling with both hard and soft constraints.

## Overview

This system uses ASP (Answer Set Programming) to solve the automatic scheduling problem, commonly known as the timetabling problem. It generates optimal schedules that:
- Satisfy all mandatory constraints (hard constraints)
- Optimize preferences and quality metrics (soft constraints)

## Files

### Core Files

1. **`scheduling.lp`** - Main problem definition
   - Entity definitions (courses, instructors, rooms, time slots)
   - Course properties (duration, capacity requirements)
   - Instructor assignments
   - Student groups and requirements
   - Decision variables and helper predicates

2. **`hard_constraints.lp`** - Hard constraints (HC)
   - Must be satisfied for a valid schedule
   - Includes 12 constraint categories:
     - No room conflicts (HC1)
     - No instructor conflicts (HC2)
     - No student group conflicts (HC3)
     - Room capacity requirements (HC4)
     - Lab room requirements (HC5)
     - Time slot validity (HC6)
     - Course scheduling requirements (HC7-HC9)
     - Instructor availability (HC10)
     - Consecutive periods (HC11)
     - Same day constraints (HC12)

3. **`soft_constraints.lp`** - Soft constraints (SC)
   - Optimization criteria with weighted preferences
   - 12 optimization categories:
     - Instructor time preferences (SC1)
     - Avoid unpreferred days (SC2)
     - Balanced instructor workload (SC3)
     - Compact schedules (SC4)
     - Room utilization efficiency (SC5)
     - Avoid early/late times (SC6)
     - Spread courses across week (SC7)
     - Minimize room changes (SC8)
     - Student break times (SC9)
     - Popular time slots (SC10)
     - Minimize building transitions (SC11)
     - Balanced weekly schedule (SC12)

4. **`example_instance.lp`** - Sample test data
   - Smaller dataset for quick testing
   - 5 courses, 3 instructors, 3 rooms
   - Demonstrates system functionality

## Requirements

- **Clingo** (Answer Set solver) - Version 5.0 or higher
- Alternative solvers: DLV, Clasp

### Installation

**Windows:**
```cmd
conda install -c potassco clingo
```
or download from: https://potassco.org/clingo/

**Linux:**
```bash
sudo apt-get install gringo clasp
```

**macOS:**
```bash
brew install clingo
```

## Usage

### Running the Full System

To generate a schedule with all constraints:

```cmd
clingo scheduling.lp hard_constraints.lp soft_constraints.lp 0
```

**Parameters:**
- `0` - Find all optimal solutions
- `1` - Find one optimal solution (faster)
- `-n 5` - Find up to 5 solutions

### Running with Example Data

To test with the smaller example:

```cmd
clingo example_instance.lp hard_constraints.lp soft_constraints.lp 1
```

### Running Only Hard Constraints

To find any valid schedule (without optimization):

```cmd
clingo scheduling.lp hard_constraints.lp 1
```

### Advanced Options

**With optimization statistics:**
```cmd
clingo scheduling.lp hard_constraints.lp soft_constraints.lp 1 --opt-mode=optN
```

**With specific time limit (30 seconds):**
```cmd
clingo scheduling.lp hard_constraints.lp soft_constraints.lp 1 --time-limit=30
```

**Verbose output:**
```cmd
clingo scheduling.lp hard_constraints.lp soft_constraints.lp 1 -V
```

**Save output to file:**
```cmd
clingo scheduling.lp hard_constraints.lp soft_constraints.lp 1 > schedule_output.txt
```

## Understanding the Output

### Sample Output

```
assigned(cs101,monday,2,room_a101)
assigned(math101,wednesday,1,room_a102)
assigned(phys101,friday,3,lab_c301)
...
OPTIMUM FOUND
```

### Output Interpretation

Each line `assigned(Course, Day, Period, Room)` means:
- **Course**: The course being scheduled
- **Day**: Day of the week (monday, tuesday, etc.)
- **Period**: Time period (1-8, representing time blocks)
- **Room**: Assigned room/classroom

**Example:**
`assigned(cs101,monday,2,room_a101)` means:
- Course CS101 is scheduled on Monday, starting at period 2, in room A101

### Optimization Levels

When soft constraints are included, you'll see optimization information:
```
Optimization: -15@4 8@5 12@3 6@2 4@1
```

This shows the penalty values at each priority level:
- `@5` - Highest priority (most important preferences)
- `@4` - High priority
- `@3` - Medium priority
- `@2` - Low-medium priority
- `@1` - Lowest priority

Lower numbers (or negative) are better.

## Customization

### Adding New Courses

In `scheduling.lp`, add:
```prolog
course(new_course).
duration(new_course, 2).
requires_capacity(new_course, 30).
teaches(instructor_name, new_course).
```

### Adding New Constraints

**Hard Constraint Example:**
In `hard_constraints.lp`:
```prolog
% Courses cannot start after period 6
:- assigned(C, D, P, R), P > 6.
```

**Soft Constraint Example:**
In `soft_constraints.lp`:
```prolog
% Prefer morning classes (periods 1-4)
:~ assigned(C, D, P, R), P > 4. [2@2, C, afternoon]
```

### Modifying Time Slots

Change the period range in `scheduling.lp`:
```prolog
period(1..10).  % For 10 time periods instead of 8
```

### Adjusting Optimization Weights

In `soft_constraints.lp`, modify the weights in weak constraints:
```prolog
:~ assigned(C, D, P, R), teaches(I, C), avoids_day(I, D).
   [10@5, C, I, D]  % Changed from 8 to 10 for higher penalty
```

## Problem Structure

### Decision Variables

The main decision variable is:
```prolog
1 { assigned(C, D, P, R) : timeslot(D, P), room(R) } 1 :- course(C).
```

This generates: "For each course C, choose exactly one combination of day D, period P, and room R."

### Helper Predicates

- `occupies(C, D, P)` - Course C occupies period P on day D (considers duration)
- `instructor_busy(I, D, P)` - Instructor I is teaching at day D, period P
- `group_busy(G, D, P)` - Student group G has class at day D, period P
- `room_occupied(R, D, P)` - Room R is in use at day D, period P

## Troubleshooting

### No Solution Found (UNSATISFIABLE)

**Causes:**
- Over-constrained problem (conflicting hard constraints)
- Insufficient resources (not enough rooms or time slots)
- Impossible instructor assignments

**Solutions:**
1. Add more rooms or time periods
2. Reduce course load
3. Check for conflicting constraints
4. Run with only hard constraints to identify the issue:
   ```cmd
   clingo scheduling.lp hard_constraints.lp 1
   ```

### Very Slow Performance

**Solutions:**
1. Reduce the search space:
   - Limit time slots
   - Use fewer courses for testing
2. Find first solution instead of optimal:
   ```cmd
   clingo scheduling.lp hard_constraints.lp 1
   ```
3. Set time limit:
   ```cmd
   clingo scheduling.lp hard_constraints.lp soft_constraints.lp 1 --time-limit=60
   ```

### Poor Quality Solutions

**Solutions:**
1. Adjust soft constraint weights
2. Add more specific preferences
3. Run with `--opt-mode=optN` for better optimization
4. Increase solution search: `clingo ... 0` (find all optimal)

## Theory and Background

### Answer Set Programming (ASP)

ASP is a declarative programming paradigm for solving combinatorial optimization problems. It consists of:

1. **Facts**: Ground truths (e.g., `course(cs101)`)
2. **Rules**: Logical implications (e.g., `scheduled_at(C,D,P) :- assigned(C,D,P,R)`)
3. **Constraints**: Conditions that must hold (e.g., `:- room_conflict(...)`)
4. **Weak Constraints**: Preferences to optimize (e.g., `:~ penalty_condition. [weight@priority]`)

### The Scheduling Problem

The automatic scheduling problem (timetabling) is NP-complete, meaning:
- No known polynomial-time algorithm exists
- ASP efficiently explores the solution space using constraint propagation and search

### Optimization Strategy

The system uses **lexicographic optimization**:
1. First, satisfy all hard constraints
2. Then, minimize violations of soft constraints by priority level
3. Within each priority, minimize total weighted penalty

## Extensions

### Possible Enhancements

1. **Room buildings and distance**: Add building locations and minimize transitions
2. **Course dependencies**: Enforce prerequisites and co-requisites
3. **Curriculum constraints**: Balance courses per semester/term
4. **Equipment requirements**: Special room features (projectors, labs, etc.)
5. **Instructor qualifications**: Match courses to qualified instructors
6. **Student enrollment data**: Use actual enrollment numbers
7. **Multi-week patterns**: Schedule across multiple weeks
8. **Exam scheduling**: Separate module for exam timetabling

### Research Extensions

Based on common scheduling literature:
- **Fairness metrics**: Ensure equitable treatment of all stakeholders
- **Robustness**: Generate stable schedules resistant to changes
- **Multi-objective optimization**: Pareto-optimal solutions
- **Uncertainty handling**: Deal with variable enrollments

## References

### ASP Resources
- Potassco Guide: https://potassco.org/doc/
- Clingo Documentation: https://potassco.org/clingo/
- ASP Core Language: https://arxiv.org/abs/1911.04326

### Scheduling Problems
- Educational Timetabling: ITC (International Timetabling Competition)
- University Course Timetabling Problem (UCTP)
- Examination Timetabling Problem (ETP)

## License

This scheduling system is provided as-is for educational and research purposes.

## Contact and Support

For questions or issues:
1. Check Clingo documentation: https://potassco.org/
2. Review ASP-Core-2 standard
3. Consult timetabling research literature

---

**Version:** 1.0  
**Last Updated:** December 2025  
**Compatible with:** Clingo 5.0+
