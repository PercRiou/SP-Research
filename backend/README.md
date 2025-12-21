# Scheduling System - Backend API

A comprehensive FastAPI-based REST API for academic course scheduling with automatic solver integration and manual schedule validation.

## Overview

This system manages all aspects of academic scheduling:

- **Master Data Management**: Departments, professors, rooms, courses, curricula, and timeslots
- **Schedule Generation**: Automatic scheduling via solver (ASP/ILP)
- **Schedule Validation**: Manual schedule checking via CSV/Excel upload
- **Constraint Management**: Hard and soft constraint enforcement
- **Violation Tracking**: Detailed logging of all constraint violations

## Architecture

### Technology Stack

- **Framework**: FastAPI (Python)
- **Database**: MySQL 8.0+
- **ORM**: SQLAlchemy 2.0+
- **Data Processing**: Pandas
- **Async**: Uvicorn (ASGI server)

### 17 Normalized Tables

1. **departments** - Organizational units
2. **professors** - Faculty with teaching loads and constraints
3. **professor_timeslots** - Per-professor availability (fixed/preferred/forbidden)
4. **custodians** - Lab/room staff
5. **rooms** - Teaching spaces (labs and classrooms)
6. **room_department** - Room ownership mapping
7. **timeslots** - Canonical time blocks
8. **curriculum_versions** - Curriculum revisions per department
9. **courses** - Course catalog
10. **course_departments** - Course ownership mapping
11. **course_offerings** - Actual course sections
12. **course_timeslots** - Course-level timing requirements
13. **violation_rules** - Hard/soft constraint definitions
14. **solver_runs** - Scheduling attempt metadata
15. **manual_schedule_uploads** - Manual schedule validation records
16. **generated_schedules** - Final timetable entries
17. **schedule_violations** - Constraint violation log

## Setup Instructions

### Prerequisites

- Python 3.10+
- MySQL 8.0+
- pip or poetry

### Installation

1. **Clone and navigate**:
```bash
cd backend
```

2. **Create virtual environment**:
```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. **Install dependencies**:
```bash
pip install -r requirements.txt
```

Or with Poetry:
```bash
poetry install
```

4. **Configure environment**:
```bash
cp .env.example .env
# Edit .env with your database credentials
```

5. **Initialize database**:
```bash
mysql -u root -p < ../database/schema.sql
```

6. **Run migrations (if needed)**:
```bash
python -m app.database  # Or use Alembic for production
```

7. **Start server**:
```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Access API at: `http://localhost:8000`
Interactive docs: `http://localhost:8000/docs`

## Seeding: CPE/ECE Sample Data

If you want a realistic sample dataset for the **ECE** and **CPE** departments (rooms imported from CSV + curriculum versions + year-level offerings), run:

- Local (uses your configured DB env vars): `python backend/seed_cpe_ece_sample.py`
- Docker (backend container): `docker compose exec backend python seed_cpe_ece_sample.py`

By default, the seeder reads CSV inputs from the repo folder `cpe_ece_department/`:

- Rooms: `ECE-CPE Department - Rooms _ Custodians.csv` (fallback: `room.csv`)
- Curricula: `new ece curriculum.csv`, `old ece curriculum.csv`, `new cpe curriculum.csv`, `old cpe curriculum.csv`

In Docker, since the image only copies `backend/`, the same CSVs are also bundled under `backend/seed_data/cpe_ece_department/` and the seeder will automatically fall back to that path.

To use a different folder, set `CPE_ECE_DATA_DIR`.

Windows PowerShell example:

```powershell
$env:CPE_ECE_DATA_DIR = "C:\\path\\to\\your\\csvs"; python backend/seed_cpe_ece_sample.py
```

## API Endpoints

### Health & Info

- `GET /` - API information
- `GET /health` - Health check

### Master Data CRUD

#### Departments
- `GET /api/departments` - List all
- `GET /api/departments/{id}` - Get specific
- `POST /api/departments` - Create
- `PUT /api/departments/{id}` - Update
- `DELETE /api/departments/{id}` - Delete
- `GET /api/departments/{id}/professors` - Get professors in department
- `GET /api/departments/{id}/rooms` - Get assigned rooms
- `GET /api/departments/{id}/courses` - Get offered courses

#### Professors
- `GET /api/professors` - List (filterable by department, is_chair)
- `GET /api/professors/{id}` - Get specific
- `POST /api/professors` - Create
- `PUT /api/professors/{id}` - Update
- `DELETE /api/professors/{id}` - Delete
- `GET /api/professors/{id}/timeslots` - Get availability constraints
- `GET /api/professors/{id}/courses` - Get course offerings
- `POST /api/professors/{id}/timeslots` - Add timeslot constraint
- `PUT /api/professors/{id}/timeslots/{ts_id}` - Update constraint
- `DELETE /api/professors/{id}/timeslots/{ts_id}` - Remove constraint

#### Rooms
- `GET /api/rooms` - List (filterable by is_lab, capacity)
- `GET /api/rooms/{id}` - Get specific
- `POST /api/rooms` - Create
- `PUT /api/rooms/{id}` - Update
- `DELETE /api/rooms/{id}` - Delete
- `GET /api/rooms/{id}/departments` - Get assigned departments
- `POST /api/rooms/{id}/departments` - Assign to department
- `DELETE /api/rooms/{id}/departments/{dept_id}` - Unassign from department

#### Timeslots
- `GET /api/timeslots` - List (filterable by day, is_blocked)
- `GET /api/timeslots/{id}` - Get specific
- `POST /api/timeslots` - Create
- `PUT /api/timeslots/{id}` - Update
- `DELETE /api/timeslots/{id}` - Delete

#### Courses
- `GET /api/courses` - List (filterable by year_level, is_lab)
- `GET /api/courses/{id}` - Get specific
- `POST /api/courses` - Create
- `PUT /api/courses/{id}` - Update
- `DELETE /api/courses/{id}` - Delete
- `GET /api/courses/{id}/departments` - Get offering departments
- `POST /api/courses/{id}/departments` - Add department
- `DELETE /api/courses/{id}/departments/{dept_id}` - Remove department
- `GET /api/courses/{id}/timeslots` - Get timing requirements
- `POST /api/courses/{id}/timeslots` - Add requirement
- `DELETE /api/courses/{id}/timeslots/{ts_id}/{type}` - Remove requirement

#### Curriculum Versions
- `GET /api/curriculum` - List (filterable by department, version_year)
- `GET /api/curriculum/{id}` - Get specific
- `POST /api/curriculum` - Create
- `PUT /api/curriculum/{id}` - Update
- `DELETE /api/curriculum/{id}` - Delete
- `GET /api/curriculum/{id}/courses` - Get courses in curriculum

#### Course Offerings
- `GET /api/offerings` - List (filterable by academic_year, semester, course, professor)
- `GET /api/offerings/{id}` - Get specific
- `POST /api/offerings` - Create
- `PUT /api/offerings/{id}` - Update
- `DELETE /api/offerings/{id}` - Delete
- `GET /api/offerings/{id}/schedules` - Get generated schedules

#### Violation Rules
- `GET /api/violations` - List (filterable by constraint_type)
- `GET /api/violations/{id}` - Get specific
- `POST /api/violations` - Create
- `PUT /api/violations/{id}` - Update
- `DELETE /api/violations/{id}` - Delete

### Scheduling Operations

#### Automatic Scheduling
- `POST /api/scheduler/runs` - Trigger solver (query: academic_year, semester)
- `GET /api/scheduler/runs` - List solver runs (filterable)
- `GET /api/scheduler/runs/{id}` - Get run details
- `GET /api/scheduler/runs/{id}/schedules` - Get generated schedules
- `GET /api/scheduler/runs/{id}/statistics` - Get run statistics
- `DELETE /api/scheduler/runs/{id}` - Delete run

#### Manual Schedule Upload
- `POST /api/manual-upload/upload` - Upload CSV/Excel (academic_year, semester)
- `GET /api/manual-upload/uploads` - List uploads (filterable)
- `GET /api/manual-upload/uploads/{id}` - Get upload details
- `GET /api/manual-upload/uploads/{id}/schedules` - Get uploaded schedules
- `GET /api/manual-upload/uploads/{id}/violations` - Get violation report
- `DELETE /api/manual-upload/uploads/{id}` - Delete upload

#### Schedule Viewing & Queries
- `GET /api/schedules` - List all (filterable by academic_year, semester, source)
- `GET /api/schedules/{id}` - Get specific entry
- `GET /api/schedules/{id}/violations` - Get violations for entry
- `GET /api/schedules/by-professor/{prof_id}` - Get professor schedule
- `GET /api/schedules/by-room/{room_id}` - Get room schedule
- `GET /api/schedules/by-course/{course_id}` - Get course schedule
- `GET /api/schedules/by-offering/{offering_id}` - Get offering schedule
- `GET /api/schedules/by-curriculum/{curr_id}` - Get curriculum schedule
- `GET /api/schedules/violations/by-schedule/{schedule_id}` - Detailed violation info
- `GET /api/schedules/report/by-year-semester` - Comprehensive report

## Data Models - Request/Response Schemas

All request/response models are defined in `app/schemas.py` with:
- Type validation via Pydantic
- Email validation for email fields
- Enum constraints for categorical fields
- Optional fields where appropriate
- ORM model conversion via `from_attributes = True`

## Validators & Utilities

### ScheduleValidator (`app/validators.py`)
- Room capacity checking
- Room conflict detection (double-booking)
- Professor conflict detection
- Professor availability constraint checking
- Course-timeslot requirement validation

### ViolationScorer
- Rule penalty point calculation
- Violation categorization (hard/soft)
- Total penalty scoring

### ConflictDetector
- Professor schedule conflicts
- Room schedule conflicts
- Schedule retrievals by entity

## Environment Variables

```env
# Database
DB_USER=root
DB_PASSWORD=password
DB_HOST=localhost
DB_PORT=3306
DB_NAME=scheduling_system

# API
API_TITLE=Scheduling System API
API_VERSION=0.1.0
DEBUG=True

# Solver
SOLVER_TYPE=clingo
SOLVER_PATH=clingo
SOLVER_TIMEOUT=300

# Upload
MAX_UPLOAD_SIZE_MB=50
UPLOAD_DIRECTORY=./uploads
```

## Manual Schedule Upload Format

CSV/Excel files should include columns:
```
course_code    professor_id   section_id   room_code   day_of_week   start_time   end_time   meeting_type
CS101          101            A            A101        Monday        09:00        10:30      lecture
CS101          101            A            LAB01       Wednesday     14:00        15:30      lab
```

## Important Notes

### Master Data
- All master data (departments, professors, rooms, courses, etc.) is **pre-populated** via SQL scripts
- No CSV/Excel import for master data
- Admin management via API forms/SQL

### CSV/Excel
- Only used for **manual schedule validation**
- Not for data entry
- Validates against pre-populated master data

### Referential Integrity
- All foreign key constraints enabled
- Cascading deletes where appropriate
- Orphan data prevented by RESTRICT constraints

## Testing

```bash
# Run with test database
DB_NAME=scheduling_system_test uvicorn app.main:app --reload

# Access interactive docs
curl http://localhost:8000/docs
```

## Future Enhancements

1. **Solver Integration**: Implement actual solver execution (Clingo/ILP)
2. **Authentication**: Add JWT-based auth
3. **Authorization**: Role-based access control
4. **Caching**: Redis for frequently accessed data
5. **Async Processing**: Background tasks for long-running solves
6. **WebSocket**: Real-time solver progress updates
7. **Reporting**: Enhanced analytics and PDF export
8. **Versioning**: API versioning support
9. **Rate Limiting**: API rate limiting
10. **Logging**: Structured logging and audit trail

## Support & Documentation

- **Interactive API Docs**: `http://localhost:8000/docs` (Swagger UI)
- **Alternative Docs**: `http://localhost:8000/redoc` (ReDoc)
- **Database Schema**: `../database/schema.sql`

## File Structure

```
backend/
├── app/
│   ├── __init__.py
│   ├── main.py                 # FastAPI app setup
│   ├── database.py             # Database connection
│   ├── models.py               # SQLAlchemy ORM models (17 tables)
│   ├── schemas.py              # Pydantic request/response models
│   ├── validators.py           # Constraint validation logic
│   └── routers/
│       ├── __init__.py
│       ├── departments.py      # Department endpoints
│       ├── professors.py       # Professor & timeslot endpoints
│       ├── rooms.py            # Room endpoints
│       ├── timeslots.py        # Timeslot endpoints
│       ├── courses.py          # Course & department endpoints
│       ├── curriculum.py       # Curriculum endpoints
│       ├── offerings.py        # Course offering endpoints
│       ├── violations.py       # Violation rule endpoints
│       ├── scheduler.py        # Solver integration
│       ├── manual_upload.py    # Manual schedule upload
│       └── schedules.py        # Schedule viewing & queries
├── requirements.txt            # Python dependencies
├── .env.example               # Environment template
└── README.md                  # This file
```

## License

TBD
