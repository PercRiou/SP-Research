# Manual Upload Guide

## Purpose

The Manual Upload feature, surfaced in the frontend as the Manual Checker, validates uploaded historical or manually prepared schedules against the current scheduling rules and supporting master data.

It is designed for comparison and auditing, not for generating schedules. The checker accepts uploaded schedule rows, resolves them against current offerings where possible, applies a mix of local CSV-first checks and DB-backed checks, and returns a completeness report, violation report, and summary metrics.

## Main Features

### Supported Upload Flow

- Upload CSV or Excel files through the Manual Checker page.
- Store each upload as a ManualScheduleUpload record plus per-row ManualScheduleRawRow records.
- List recent uploads and reopen them later without re-uploading.
- Download the checked upload as CSV.
- Delete one upload or multiple uploads.

### Input Normalization

- Header aliases are normalized so common variants map into the manual checker schema.
- Leading asterisks are stripped from all uploaded columns during shared cell-text normalization.
- Teacher names are additionally normalized for professor matching.
- Section values are normalized before offering lookup.
- Days and times are expanded and parsed into canonical forms before validation.

### Validation Modes

- `partial`: used when required upload fields are missing; violation evaluation is skipped until file data is complete.
- `full`: used when the upload is complete enough for full evaluation.

### Completeness and Similarity Reporting

- Completeness score is reported as a percentage.
- Similarity score is reported for full comparisons using the `Data difference rows` summary.
- `Data difference rows` only counts matching-related support-data differences: room resolution failures, missing course-section offerings, and teacher mismatches or unresolved teacher identities. Invalid day or meeting type values, fallback offering notes, and unresolved program mapping still appear in the report but do not change this count.
- Missing-data, data-difference, and manual-interval row counts are shown in the validation report.

### Violation Reporting

- Hard and soft violation counts are returned separately.
- Violation cards include row-derived context such as course code, section, room, day, and time.
- A summarized rule breakdown and full violation list are available per upload.
- Manual-upload metrics include:
  - `schedule_count`
  - `total_penalty_points`
  - `max_penalty_points`
  - `points`
  - `csr`
  - `hard_violation_count`
  - `soft_violation_count`
  - `completeness_score`
  - `similarity_score`

### Transparency for Skipped Constraints

- The API and frontend explicitly surface skipped constraints.
- Recent upload cards, the validation report modal, and the violations modal all display skipped constraints.

## Accepted Input Shape

The manual checker expects these canonical columns:

- `Program`
- `Year Level`
- `SUBJ_CODE`
- `SECTION`
- `SUBJECT_TITLE`
- `PAY_UNITS`
- `LEC`
- `LAB`
- `DAY`
- `TIMEFROM`
- `TIMETO`
- `ROOM`
- `TEACHER`
- `NO_OF_ENLISTED`

Common header aliases are accepted and normalized before processing.

## Matching Behavior

### Offering Resolution

For each uploaded row, the checker attempts to resolve a current CourseOffering using:

- course code
- section
- academic year
- semester
- program/department

The current matcher also accepts department-suffixed course variants when the uploaded CSV uses the unsuffixed base code. Examples:

- `GEAL101` can resolve to `GEAL101-CPE`
- `GEAL103` can resolve to `GEAL103-CPE`
- `QECA030` can resolve to `QECA030-ECE`

This fixes false “No offering found” cases caused by split shared-course codes in the seed data.

### Professor Resolution

Teacher names are resolved against professors using normalized forms such as:

- `Last, First`
- `Last, First Middle...`
- `First Last`

Comma-separated last-name-first forms are handled well. Reversed no-comma forms are more limited unless they happen to match the stored full-name heuristics.

## CSV-First Local Validation

The manual checker intentionally performs many checks directly from uploaded rows so historical schedules can still be evaluated even when current DB state does not perfectly mirror the original schedule.

### Local or Upload-Driven Checks

These checks are performed locally or from row-level upload data in the current implementation:

- `HC2`: professor overlap
- `HC3`: room overlap
- `HC4`: room capacity vs `NO_OF_ENLISTED`
- `HC7`: 3 consecutive teacher classes
- `HC8`: 3 consecutive section classes
- `HC9`: consecutive lab classes
- `HC17`: lecture day-pairing/day-pattern compatibility for unmatched lecture rows using shared solver patterns
- `HC20`: consecutive 3-hour classes
- `SC2`: teaching pay-unit overload from uploaded `PAY_UNITS`
- `SC4`: 1st- and 2nd-year night/late class avoidance
- `SC6`: teaching-days gap / non-consecutive teaching days and excessive distinct teaching days
- `SC7`: Saturday avoidance

### Offering-Dependent Checks When a Match Exists

When a row resolves to a current offering, the checker can also use offering-backed validations such as:

- room type compatibility
- professor timeslot constraints
- professor preference checks
- room and timeslot locks
- meeting-pattern checks tied to offering metadata
- course timeslot requirement checks
- course room policy checks

## Skipped Constraints

### Always Skipped

- `HC10`: professor mastery
- `HC14`: professor-lock enforcement

These are intentionally excluded from the manual-upload CSR denominator.

### Conditionally Skipped

- `HC2` for rows whose teacher cannot be resolved to a DB professor; the checker falls back to name-based handling instead of professor-id matching.
- `HC15` when no exact offering match exists.
- `HC16` when no exact offering match exists.
- `CR1` when no exact offering match exists.
- `CR2` when no exact offering match exists.

`HC17` is no longer globally skipped for unmatched lecture rows; a local solver-pattern version is now applied.
`SC5` is now evaluated in manual upload using upload-local consecutive-triplet occupancy.

## Frontend Features

The Manual Checker page currently provides:

- drag-and-drop or file-picker upload
- multi-file evaluation
- recent uploads list
- cached recent uploads when navigating away and back
- automatic refresh of recent uploads on focus/visibility return
- select-all and batch delete for recent uploads
- validation report modal
- violations modal
- skipped-constraints panel
- completeness and similarity display

## API Endpoints

Manual upload endpoints currently include:

- `POST /api/manual-upload/upload`
- `GET /api/manual-upload/uploads`
- `GET /api/manual-upload/uploads/{id}`
- `GET /api/manual-upload/uploads/{id}/completeness`
- `GET /api/manual-upload/uploads/{id}/schedules`
- `GET /api/manual-upload/uploads/{id}/violations`
- `GET /api/manual-upload/uploads/{id}/download.csv`
- `DELETE /api/manual-upload/uploads/{id}`

## Notable Recent Changes

This section summarizes the main manual-upload improvements that were recently implemented.

### Metrics and Scoring

- Added a dedicated `metrics` payload for manual-upload violations.
- Corrected CSR and max-penalty calculations to exclude skipped rules.
- Manual-upload CSR now normalizes against the expanded validated schedule entries, so multi-day rows such as `MW` and `T/Th` are scored against the actual meetings that were checked.
- Added `similarity_score` to upload, completeness, and violations payloads.
- Displayed similarity percentage in the frontend.

### Better Violation Context

- Enriched violation cards with row-derived room, day, time, course code, section, and course-offering labels.

### Skipped-Constraint Visibility

- Added explicit `skipped_constraints` payloads.
- Rendered skipped constraints in the recent upload cards, completeness modal, and violations modal.

### Local Rule Coverage Improvements

- Added local `HC17` evaluation for unmatched lecture rows using shared solver day-pattern semantics.
- Added local `SC5` professor-gap evaluation using the validator's consecutive-triplet gap model.
- Kept `SC4`, `SC6`, and `SC7` explicitly covered in the manual checker with regression tests.

### Matching Improvements

- Fixed offering lookup so uploaded unsuffixed course codes can match department-suffixed DB offerings.
- Expanded leading-asterisk stripping from teacher names to all uploaded columns.

### Frontend Reliability

- Fixed rendering issues in the Manual Checker page.
- Preserved recent uploads when navigating away and back to the page.
- Added reload behavior on page focus and tab visibility return.

## Known Limitations

- Manual upload is still intentionally different from solver-run validation in some areas, because it favors CSV-first historical evaluation over strict dependence on current DB metadata.
- Some offering-dependent rules still require an exact matched offering and cannot be fully reconstructed from CSV alone.

## Recommended Mental Model

Use the Manual Checker as a hybrid validator:

- CSV-first for resilience against historical drift
- DB-assisted when a reliable current offering match exists
- explicit about what is skipped instead of silently pretending every rule was checked

That balance is what makes the feature useful for auditing legacy schedules while still leveraging the current scheduling database.