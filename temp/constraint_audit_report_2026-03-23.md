# Constraint Audit Report

Date: 2026-03-23

## Scope

Audited three constraint families:

- `ProfessorTimeslot`
- `CourseTimeslot`
- `CourseRoom`

Coverage included:

- validator behavior
- manual/manual-interval validator behavior where applicable
- ASP solver enforcement
- LP solver enforcement

## Executed Test Suite

Command executed:

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests/test_constraint_enforcement_matrix.py backend/tests/test_professor_unavailability_overlap.py backend/tests/test_manual_upload_local_violations.py -q
```

Result:

- `31 passed`

## Added Focused Regression Tests

File:

- `backend/tests/test_constraint_enforcement_matrix.py`

New checks added:

- professor fixed-timeslot hard enforcement
- course-timeslot preference-only rows stay non-hard in validator
- course-timeslot manual interval validation rejects covered slots outside the allowed/required set
- course-room `meeting_type='any'` fallback policy
- ASP respects required `CourseTimeslot`
- LP respects required `CourseTimeslot`
- ASP respects allowed `CourseRoom`
- LP respects allowed `CourseRoom`

## Results By Constraint

### ProfessorTimeslot

Status: working in tested paths

Validated:

- forbidden overlap is rejected by validator
- fixed-timeslot restriction rejects scheduling outside fixed availability
- ASP avoids overlapping forbidden professor timeslots
- LP avoids overlapping forbidden professor timeslots

Conclusion:

- hard professor availability enforcement is working in the validator and both solvers for the tested cases

### CourseTimeslot

Status: working in tested paths

Validated:

- `is_required=True` acts as a hard restriction
- manual interval validation checks covered slot ids, not just exact slot ids
- `is_required=False` rows behave as preferences only in validator logic
- ASP respects required course timeslots
- LP respects required course timeslots

Conclusion:

- required course-timeslot constraints are enforced correctly in the tested validator and solver paths
- non-required course-timeslot rows are currently treated as non-hard preferences

### CourseRoom

Status: partially consistent, important semantic mismatch found

Validated:

- ASP restricts placement to configured allowed rooms
- LP restricts placement to configured allowed rooms
- validator room-policy lookup correctly applies `meeting_type='any'` fallback

Additional probe:

- `validate_schedule_entry()` with a lecture placed in a type-compatible room outside the configured `CourseRoom` set returned:
  - `is_valid=True`
  - no hard violation
  - soft warning `CR2`

## Finding

### CourseRoom semantics are inconsistent between solver and validator/manual evaluation

Observed behavior:

- solvers treat `CourseRoom` rows as a hard allow-list
- validator/manual schedule evaluation treats a type-compatible but non-configured room as a soft warning (`CR2`), not a hard failure

Impact:

- a schedule can be considered valid by validator/manual checks even though the solvers would not generate that room assignment
- this can create confusion when users add `CourseRoom` constraints and expect them to behave as hard constraints everywhere

Likely relevant code areas:

- `backend/app/solvers/asp_solver.py`
- `backend/app/solvers/lp_solver.py`
- `backend/app/validators.py`

## Overall Assessment

- `ProfessorTimeslot`: good in tested paths
- `CourseTimeslot`: good in tested paths
- `CourseRoom`: solver enforcement is working, but validator/manual evaluation is softer than solver behavior

## Recommended Next Step

Decide the intended business rule for `CourseRoom`:

- if `CourseRoom` is supposed to be hard everywhere, align validator/manual evaluation to raise a hard violation
- if `CourseRoom` is supposed to be soft/preferred outside solver generation, then solver behavior should be reconsidered or documented clearly
