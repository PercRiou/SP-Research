# Quick Start Guide - Scheduling System

## 5-Minute Setup

### Prerequisites
- Python 3.10+
- MySQL 8.0+
- Git (optional)

### Step 1: Install Dependencies (2 minutes)

```bash
cd backend
pip install -r requirements.txt
```

### Step 2: Configure Database (1 minute)

```bash
# Copy and edit environment file
cp .env.example .env

# Edit .env with your MySQL credentials:
# DB_USER=root
# DB_PASSWORD=your_password
# DB_HOST=localhost
# DB_PORT=3306
# DB_NAME=scheduling_system
```

### Step 3: Initialize Database (1 minute)

```bash
# Create database and tables
mysql -u root -p < ../database/schema.sql

# Or if MySQL is already running:
mysql -u root -p scheduling_system < ../database/schema.sql
```

### Step 4: Seed Sample Data (1 minute)

```bash
# From backend directory
python seed_database.py
```

Expected output:
```
Creating departments...
Creating timeslots...
Creating custodians...
Creating rooms...
Creating professors...
Creating curriculum versions...
Creating courses...
Creating course offerings...
Creating violation rules...
✓ Database seeded successfully!
  - 3 Departments
  - 20 Timeslots
  - 2 Custodians
  - 4 Rooms
  - 3 Professors
  - 2 Curriculum Versions
  - 3 Courses
  - 3 Course Offerings
  - 5 Violation Rules
```

### Step 5: Start Server

```bash
# From backend directory
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

You should see:
```
INFO:     Uvicorn running on http://0.0.0.0:8000
INFO:     Application startup complete
```

---

## Accessing the API

### 🎯 Interactive Documentation (Recommended)
Open your browser: **http://localhost:8000/docs**

This gives you:
- Complete API documentation
- Try-it-out interface
- Request/response examples
- Automatic schema validation

### Alternative: ReDoc Format
**http://localhost:8000/redoc**

### Health Check
```bash
curl http://localhost:8000/health
```

Expected response:
```json
{"status": "ok"}
```

---

## First API Calls

### 1. List All Departments
```bash
curl http://localhost:8000/api/departments
```

Response:
```json
[
  {
    "department_id": 1,
    "department_code": "CS",
    "department_name": "Computer Science",
    "description": "Department of Computer Science and Engineering",
    "created_at": "2024-12-12T...",
    "updated_at": "2024-12-12T..."
  },
  ...
]
```

### 2. Get Specific Department
```bash
curl http://localhost:8000/api/departments/1
```

### 3. List Professors
```bash
curl http://localhost:8000/api/professors
```

### 4. List Rooms
```bash
curl http://localhost:8000/api/rooms
```

### 5. List Courses
```bash
curl http://localhost:8000/api/courses
```

### 6. List Course Offerings
```bash
curl "http://localhost:8000/api/offerings?academic_year=2024&semester=1"
```

---

## Create New Data

### Example: Create a New Department

```bash
curl -X POST http://localhost:8000/api/departments \
  -H "Content-Type: application/json" \
  -d '{
    "department_code": "BIO",
    "department_name": "Biology",
    "description": "Department of Biology and Life Sciences"
  }'
```

### Example: Create a New Professor

```bash
curl -X POST http://localhost:8000/api/professors \
  -H "Content-Type: application/json" \
  -d '{
    "employee_id": "PROF004",
    "first_name": "Dr. David",
    "last_name": "Brown",
    "email": "david.brown@university.edu",
    "department_id": 1,
    "max_teaching_units": 15,
    "min_teaching_units": 8,
    "max_consecutive_classes": 3,
    "is_chair": false
  }'
```

---

## Test Manual Schedule Upload

### Create a Test CSV File (schedule.csv)

```csv
course_code,professor_id,section_id,room_code,day_of_week,start_time,end_time,meeting_type
CS101,1,A,A101,Monday,09:00,10:30,lecture
CS101,1,A,LAB01,Wednesday,14:00,15:30,lab
MATH101,3,A,A102,Monday,09:00,10:30,lecture
```

### Upload and Validate

```bash
curl -X POST http://localhost:8000/api/manual-upload/upload \
  -F "file=@schedule.csv" \
  -F "academic_year=2024" \
  -F "semester=1" \
  -F "uploaded_by=admin"
```

Response:
```json
{
  "upload_id": 1,
  "filename": "schedule.csv",
  "uploaded_by": "admin",
  "upload_timestamp": "2024-12-12T...",
  "academic_year": 2024,
  "semester": 1,
  "total_entries": 3,
  "total_violations": 0,
  "total_penalty_points": 0,
  "validation_status": "validated",
  "error_summary": null,
  "created_at": "2024-12-12T..."
}
```

### View Upload Results

```bash
# Get upload details
curl http://localhost:8000/api/manual-upload/uploads/1

# Get schedules from upload
curl http://localhost:8000/api/manual-upload/uploads/1/schedules

# Get violations from upload
curl http://localhost:8000/api/manual-upload/uploads/1/violations
```

---

## View Schedules

### Get Professor's Schedule
```bash
curl http://localhost:8000/api/schedules/by-professor/1?academic_year=2024&semester=1
```

### Get Room's Schedule
```bash
curl http://localhost:8000/api/schedules/by-room/1?academic_year=2024&semester=1
```

### Get Course Schedule
```bash
curl http://localhost:8000/api/schedules/by-course/1?academic_year=2024&semester=1
```

### Get Full Report for Semester
```bash
curl "http://localhost:8000/api/schedules/report/by-year-semester?academic_year=2024&semester=1"
```

Response:
```json
{
  "academic_year": 2024,
  "semester": 1,
  "total_schedules": 3,
  "total_violations": 0,
  "total_hard_violations": 0,
  "total_soft_violations": 0,
  "total_penalty_points": 0
}
```

---

## Troubleshooting

### Problem: "Module 'pymysql' not found"
**Solution**:
```bash
pip install pymysql
```

### Problem: "Connection refused" to MySQL
**Solution**: 
- Ensure MySQL is running
- Check credentials in `.env`
- Verify database name

### Problem: "Table already exists"
**Solution**:
```bash
# Drop and recreate database
mysql -u root -p -e "DROP DATABASE scheduling_system;"
mysql -u root -p < ../database/schema.sql
```

### Problem: Port 8000 already in use
**Solution**:
```bash
# Use a different port
uvicorn app.main:app --reload --port 8001
```

---

## Common Workflows

### Workflow 1: Create Complete Course Offering

1. **Create Course** (if not exists)
   ```bash
   POST /api/courses
   ```

2. **Create Professor** (if not exists)
   ```bash
   POST /api/professors
   ```

3. **Create Curriculum Version** (if not exists)
   ```bash
   POST /api/curriculum
   ```

4. **Create Course Offering**
   ```bash
   POST /api/offerings
   {
     "course_id": 1,
     "professor_id": 1,
     "curriculum_version_id": 1,
     "academic_year": 2024,
     "semester": 1,
     "section_id": "A",
     "expected_student_count": 40
   }
   ```

### Workflow 2: Validate Uploaded Schedule

1. **Upload CSV file**
   ```bash
   POST /api/manual-upload/upload
   ```

2. **Check validation status**
   ```bash
   GET /api/manual-upload/uploads/{upload_id}
   ```

3. **Review violations**
   ```bash
   GET /api/manual-upload/uploads/{upload_id}/violations
   ```

4. **View generated schedules**
   ```bash
   GET /api/manual-upload/uploads/{upload_id}/schedules
   ```

---

## API Key Endpoints Summary

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/api/departments` | GET/POST | List/Create departments |
| `/api/professors` | GET/POST | List/Create professors |
| `/api/professors/{id}/timeslots` | GET/POST | Manage professor availability |
| `/api/courses` | GET/POST | List/Create courses |
| `/api/offerings` | GET/POST | List/Create course offerings |
| `/api/timeslots` | GET/POST | List/Create timeslots |
| `/api/rooms` | GET/POST | List/Create rooms |
| `/api/manual-upload/upload` | POST | Upload schedule for validation |
| `/api/manual-upload/uploads` | GET | List uploads |
| `/api/schedules` | GET | View all schedules |
| `/api/schedules/by-professor/{id}` | GET | Professor schedule |
| `/api/schedules/by-room/{id}` | GET | Room schedule |
| `/api/schedules/report/by-year-semester` | GET | Semester report |

---

## Documentation Links

- **Full API Docs**: Run server and visit `/docs`
- **Implementation Details**: See `IMPLEMENTATION_SUMMARY.md`
- **Database Schema**: See `database/schema.sql`
- **Code Structure**: See `backend/README.md`
- **ORM Models**: See `app/models.py`
- **Request/Response Schemas**: See `app/schemas.py`

---

## Need Help?

1. **Check the error message** - Usually very descriptive
2. **Review API docs** - Visit http://localhost:8000/docs
3. **Check database** - Verify data exists in MySQL
4. **Check logs** - Terminal output shows request details
5. **Read README** - `backend/README.md` has comprehensive guide

---

## What's Next?

1. ✅ Explore API at `/docs`
2. ✅ Create sample data
3. ✅ Test manual schedule validation
4. ✅ Set up integration with solver (Clingo/ILP)
5. ✅ Build frontend UI
6. ✅ Configure authentication
7. ✅ Deploy to production

Happy Scheduling! 🎉
