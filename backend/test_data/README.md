# Test Data & Manual Testing Guide

## Test Files Created

### 1. **LP Solver Output Format** 
- File: `backend/test_data/sample_schedule.csv`
- Used by: Scheduler endpoint when `solver_type='lp'`
- Columns: course_id, room_id, day, start_time, end_time, meeting_type
- Purpose: Test LP solver result parsing and database persistence

### 2. **ASP Solver Output Format**
- File: `backend/test_data/sample_schedule_asp.json`
- Used by: Scheduler endpoint when `solver_type='asp'`
- Format: JSON with schedule array containing course, room, timeslot info
- Purpose: Test ASP solver result parsing and database persistence

### 3. **Manual Upload Format**
- File: `backend/test_data/sample_manual_upload.csv`
- Used by: Manual upload endpoint
- Columns: course_code, room_code, day_of_week, start_time, end_time, meeting_type, notes
- Purpose: Test manual schedule upload validation and violation detection

### 4. **Test Database Seed**
- File: `backend/test_data/seed_test_data.sql`
- Contains: Departments, professors, courses, rooms, timeslots, violation rules
- Purpose: Populate database with minimal data for testing

## Testing Steps

### Step 1: Seed Database
```bash
mysql -u root -p scheduling_system < backend/test_data/seed_test_data.sql
```

### Step 2: Test Manual Upload
```bash
curl -X POST http://localhost:8000/api/manual-upload \
  -F "file=@backend/test_data/sample_manual_upload.csv" \
  -F "academic_year=2024" \
  -F "semester=1"
```

### Step 3: Test Scheduler (LP Solver)
1. Copy sample CSV to LP output directory:
```bash
cp backend/test_data/sample_schedule.csv codes/lp/output/schedule_detailed.csv
```

2. Trigger solver run:
```bash
curl -X POST http://localhost:8000/api/scheduler/runs \
  -H "Content-Type: application/json" \
  -d '{"academic_year": 2024, "semester": 1, "solver_type": "lp"}'
```

### Step 4: Test Scheduler (ASP Solver)
1. Copy sample JSON to ASP output directory:
```bash
cp backend/test_data/sample_schedule_asp.json codes/asp/output/schedule_output.json
```

2. Trigger solver run:
```bash
curl -X POST http://localhost:8000/api/scheduler/runs \
  -H "Content-Type: application/json" \
  -d '{"academic_year": 2024, "semester": 1, "solver_type": "asp"}'
```

### Step 5: Verify Results
```bash
# List all solver runs
curl http://localhost:8000/api/scheduler/runs

# Get specific run details
curl http://localhost:8000/api/scheduler/runs/1

# Get schedules from run
curl http://localhost:8000/api/scheduler/runs/1/schedules

# Get statistics
curl http://localhost:8000/api/scheduler/runs/1/statistics
```

## Expected Results

### Manual Upload
- ✅ 6 schedules should be created
- ✅ Violations detected and stored with rule codes
- ✅ Penalty points calculated per violation rule

### Scheduler (LP)
- ✅ 4 schedules created from CSV
- ✅ Each schedule validated and violations recorded
- ✅ Total penalty points calculated
- ✅ Unmatched entries logged if any

### Scheduler (ASP)
- ✅ 4 schedules created from JSON
- ✅ Each schedule validated and violations recorded
- ✅ Total penalty points calculated
- ✅ Unmatched entries logged if any

## Troubleshooting

### No schedules created
- Check that courses, professors, and rooms exist in DB
- Verify course_code and room_code match in test files
- Check solver log output: `backend/solver_logs/`

### Violations not appearing
- Confirm violation rules seeded with correct rule_code values
- Check validator logic returns violations with rule_code
- Verify ViolationRule.rule_code mapping matches validator output

### Manual upload fails
- Ensure CSV columns match expected format
- Verify all course_code/room_code values exist in database
- Check API endpoint path and parameters
