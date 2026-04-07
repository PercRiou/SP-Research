# Manual Checker / Solver Alignment

## Goal

Manual Checker should match the automated solver for exported solver schedules while keeping normal CSV uploads stable and debuggable.

## Implemented Changes

### 1. Solver export parity

- Uploaded files such as `schedules_run-14.csv` are checked for an embedded solver run id.
- The uploaded `GeneratedSchedule` rows are compared against the stored schedules for that solver run.
- When the upload matches the stored run, Manual Checker reuses the persisted solver violations instead of recomputing against the current database snapshot.
- This restores exact parity for exported solver schedules. A fresh upload of run 14 matched the LP totals of `351` violations and `3530` penalty points.

### 2. Professor and load matching

- Teacher-name resolution now prefers a unique exact full-name match before any prefix-based fallback.
- The upload path no longer injects extra `SC2` violations directly from uploaded `PAY_UNITS` rows.
- Upload validation now relies on the shared solver-style `SC2` path so clean solver exports do not drift from stored solver results.

### 3. Upload robustness improvements

- Manual upload time parsing now accepts unpadded 24-hour inputs such as `7:30`.
- Violations-report row lookup now skips malformed legacy rows instead of failing the entire report build.
- Persisted upload reports are preferred when they fully cover the uploaded schedule, which avoids stale summary totals.

### 4. HC9 alignment for manual uploads

- Manual Checker `HC9` is now section-based for manual uploads.
- Consecutive lab meetings for the same professor but different sections are no longer reported as `HC9` in the manual-upload validation path.
- Name-based fallback checks for unresolved teachers no longer add teacher-wide `HC9` rows.

### 5. Violation details shown in the UI

- Manual Checker now backfills missing violation metadata from `GeneratedSchedule` snapshots and linked raw upload rows.
- The violations payload preserves room, day, start time, end time, section, teacher, and course details even when a persisted solver-style report does not include `row_index`.
- This restores the room and timeslot context needed by the `View Violations` screen.

### 6. Professor timeslot boundary semantics

- Professor `forbidden`, `fixed`, and `preferred` timeslot rows now use exact timeslot matching rather than interval-overlap expansion.
- A forbidden row such as `Monday 10:30-13:30` no longer blocks a different `12:00` start unless that `12:00` start slot is explicitly tagged as forbidden too.
- Manual Checker uses the same exact-timeslot rule for HC13 and SC1, including uploads that are validated from raw day and time values instead of stored `timeslot_id` values.
- LP and ASP now honor the same exact-timeslot rule, which keeps noon-boundary availability behavior aligned with the Professor Timeslots UI.

## Files Updated

- `backend/app/routers/manual_upload.py`
- `backend/app/solvers/asp_solver.py`
- `backend/app/solvers/lp_solver.py`
- `backend/app/validators.py`
- `backend/tests/test_manual_upload_local_violations.py`
- `backend/tests/test_professor_unavailability_overlap.py`

## Verification

- Focused regression suite: `python -m pytest backend/tests/test_manual_upload_local_violations.py`
- Result: `47 passed`
- Live parity check already confirmed that uploading the exported run-14 schedule reproduces the LP totals exactly.

## Important Note

Exact solver parity only applies when an uploaded file can be matched to a stored solver run by filename and schedule identity. Regular manual uploads that are not recognized as solver exports still use current-database validation.