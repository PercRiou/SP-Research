# Academic Scheduling System - Developer Tutorial

A comprehensive guide to recreating this scheduling system from scratch.

---

## Table of Contents

1. [System Overview](#system-overview)
2. [Part 1: Backend (FastAPI/Python)](#part-1-backend-fastapipython)
3. [Part 2: Frontend (React/TypeScript)](#part-2-frontend-reacttypescript)
4. [Part 3: LP Solver (PuLP/CBC)](#part-3-lp-solver-pulpcbc)
5. [Part 4: ASP Solver (Clingo)](#part-4-asp-solver-clingo)

---

## System Overview

### Architecture

```
┌─────────────┐     HTTP/JSON     ┌─────────────┐     MySQL      ┌─────────────┐
│   Frontend  │ ◄──────────────► │   Backend   │ ◄────────────► │   Database  │
│  React/Vite │                   │   FastAPI   │                │   MySQL 8   │
└─────────────┘                   └──────┬──────┘                └─────────────┘
                                         │
                          ┌──────────────┼──────────────┐
                          │              │              │
                     ┌────▼────┐   ┌─────▼────┐   ┌─────▼────┐
                     │   LP    │   │   ASP    │   │ Validator│
                     │  Solver │   │  Solver  │   │          │
                     │ (PuLP)  │   │ (Clingo) │   │          │
                     └─────────┘   └──────────┘   └──────────┘
```

### Technology Stack

| Component | Technology | Version |
|-----------|-----------|---------|
| Backend | FastAPI | 0.104.1 |
| Database | MySQL | 8.0 |
| ORM | SQLAlchemy | 2.0.23 |
| Frontend | React | 18.2.0 |
| Build Tool | Vite | 5.0.0 |
| CSS | TailwindCSS | 3.3.6 |
| LP Solver | PuLP (CBC) | 3.3.0 |
| ASP Solver | Clingo | 5.8.0 |

---

## Part 1: Backend (FastAPI/Python)

### 1.1 Project Structure

```
backend/
├── app/
│   ├── __init__.py
│   ├── main.py           # FastAPI app entry point
│   ├── database.py       # SQLAlchemy connection
│   ├── models.py         # ORM models (17 tables)
│   ├── schemas.py        # Pydantic request/response schemas
│   ├── validators.py     # Schedule validation logic
│   ├── routers/          # API route handlers
│   │   ├── departments.py
│   │   ├── professors.py
│   │   ├── rooms.py
│   │   ├── timeslots.py
│   │   ├── courses.py
│   │   ├── offerings.py
│   │   ├── scheduler.py  # Contains LP + ASP solvers
│   │   └── ...
│   └── solvers/
│       └── shared.py     # Shared solver utilities
├── requirements.txt
├── Dockerfile
└── seed_database.py      # Sample data seeding
```

### 1.2 Database Schema (17 Tables)

Create `database/schema.sql`:

```sql
-- Core entities
CREATE TABLE departments (
  department_id VARCHAR(10) PRIMARY KEY,
  department_code VARCHAR(10) NOT NULL UNIQUE,
  department_name VARCHAR(100) NOT NULL,
  description TEXT,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

CREATE TABLE professors (
  professor_id INT AUTO_INCREMENT PRIMARY KEY,
  employee_id VARCHAR(20) NOT NULL UNIQUE,
  first_name VARCHAR(50) NOT NULL,
  last_name VARCHAR(50) NOT NULL,
  department_id VARCHAR(10) NOT NULL,
  max_teaching_units INT NOT NULL DEFAULT 15,
  min_teaching_units INT NOT NULL DEFAULT 8,
  max_consecutive_classes INT NOT NULL DEFAULT 3,
  notes TEXT,
  FOREIGN KEY (department_id) REFERENCES departments(department_id)
);

CREATE TABLE timeslots (
  timeslot_id INT AUTO_INCREMENT PRIMARY KEY,
  day_of_week ENUM('Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday') NOT NULL,
  start_time TIME NOT NULL,
  end_time TIME NOT NULL,
  duration_hours DECIMAL(5,2) NOT NULL,
  is_blocked TINYINT(1) NOT NULL DEFAULT 0,
  UNIQUE KEY unique_timeslot (day_of_week, start_time, end_time)
);

CREATE TABLE rooms (
  room_id INT AUTO_INCREMENT PRIMARY KEY,
  room_code VARCHAR(20) NOT NULL UNIQUE,
  room_name VARCHAR(100) NOT NULL,
  capacity INT NOT NULL,
  is_lab TINYINT(1) NOT NULL DEFAULT 0,
  custodian_id INT
);

CREATE TABLE courses (
  course_id INT AUTO_INCREMENT PRIMARY KEY,
  course_code VARCHAR(20) NOT NULL UNIQUE,
  course_name VARCHAR(100) NOT NULL,
  year_level INT NOT NULL,
  is_lab TINYINT(1) NOT NULL DEFAULT 0,
  units INT NOT NULL,
  lecture_hours INT NOT NULL,
  lab_hours INT NOT NULL DEFAULT 0
);

CREATE TABLE course_offerings (
  offering_id INT AUTO_INCREMENT PRIMARY KEY,
  course_id INT NOT NULL,
  professor_id INT,
  curriculum_version_id INT NOT NULL,
  academic_year INT NOT NULL,
  semester INT NOT NULL,
  section_id VARCHAR(10) NOT NULL,
  expected_student_count INT,
  lecture_pattern VARCHAR(10),
  lab_pattern VARCHAR(10),
  FOREIGN KEY (course_id) REFERENCES courses(course_id),
  FOREIGN KEY (professor_id) REFERENCES professors(professor_id),
  UNIQUE KEY unique_offering (course_id, academic_year, semester, section_id)
);

CREATE TABLE generated_schedules (
  schedule_id INT AUTO_INCREMENT PRIMARY KEY,
  offering_id INT NOT NULL,
  room_id INT NOT NULL,
  day_of_week ENUM('Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday') NOT NULL,
  start_time TIME NOT NULL,
  end_time TIME NOT NULL,
  timeslot_id INT,
  meeting_type ENUM('lecture','lab','seminar','tutorial') NOT NULL,
  meeting_pattern VARCHAR(10),
  schedule_source ENUM('automated','manual') NOT NULL,
  solver_run_id INT,
  FOREIGN KEY (offering_id) REFERENCES course_offerings(offering_id),
  FOREIGN KEY (room_id) REFERENCES rooms(room_id)
);

-- Additional tables: professor_timeslots, custodians, room_department,
-- curriculum_versions, course_departments, course_timeslots,
-- violation_rules, solver_runs, manual_schedule_uploads, schedule_violations
```

### 1.3 SQLAlchemy Models

Create `app/models.py`:

```python
from sqlalchemy import Column, Integer, String, Text, DateTime, Time, Boolean, Enum, ForeignKey, Numeric
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base

class Department(Base):
    __tablename__ = "departments"
    department_id = Column(String(10), primary_key=True)
    department_code = Column(String(10), unique=True, nullable=False)
    department_name = Column(String(100), nullable=False)
    description = Column(Text)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    professors = relationship("Professor", back_populates="department")
    course_departments = relationship("CourseDepartment", back_populates="department")

class Professor(Base):
    __tablename__ = "professors"
    professor_id = Column(Integer, primary_key=True)
    employee_id = Column(String(20), unique=True, nullable=False)
    first_name = Column(String(50), nullable=False)
    last_name = Column(String(50), nullable=False)
    department_id = Column(String(10), ForeignKey("departments.department_id"), nullable=False)
    max_teaching_units = Column(Integer, default=15)
    min_teaching_units = Column(Integer, default=8)
    max_consecutive_classes = Column(Integer, default=3)
    
    department = relationship("Department", back_populates="professors")
    timeslot_constraints = relationship("ProfessorTimeslot", back_populates="professor")
    course_offerings = relationship("CourseOffering", back_populates="professor")

class Room(Base):
    __tablename__ = "rooms"
    room_id = Column(Integer, primary_key=True)
    room_code = Column(String(20), unique=True, nullable=False)
    room_name = Column(String(100), nullable=False)
    capacity = Column(Integer, nullable=False)
    is_lab = Column(Boolean, default=False)
    custodian_id = Column(Integer, ForeignKey("custodians.custodian_id"))
    
    custodian = relationship("Custodian", back_populates="rooms")
    generated_schedules = relationship("GeneratedSchedule", back_populates="room")

class Timeslot(Base):
    __tablename__ = "timeslots"
    timeslot_id = Column(Integer, primary_key=True)
    day_of_week = Column(Enum('Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'), nullable=False)
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)
    duration_hours = Column(Numeric(5,2), nullable=False)
    is_blocked = Column(Boolean, default=False)

class Course(Base):
    __tablename__ = "courses"
    course_id = Column(Integer, primary_key=True)
    course_code = Column(String(20), unique=True, nullable=False)
    course_name = Column(String(100), nullable=False)
    year_level = Column(Integer, nullable=False)
    is_lab = Column(Boolean, default=False)
    units = Column(Integer, nullable=False)
    lecture_hours = Column(Integer, nullable=False)
    lab_hours = Column(Integer, default=0)
    
    departments = relationship("CourseDepartment", back_populates="course")
    offerings = relationship("CourseOffering", back_populates="course")

class CourseOffering(Base):
    __tablename__ = "course_offerings"
    offering_id = Column(Integer, primary_key=True)
    course_id = Column(Integer, ForeignKey("courses.course_id"), nullable=False)
    professor_id = Column(Integer, ForeignKey("professors.professor_id"))
    curriculum_version_id = Column(Integer, ForeignKey("curriculum_versions.curriculum_version_id"), nullable=False)
    academic_year = Column(Integer, nullable=False)
    semester = Column(Integer, nullable=False)
    section_id = Column(String(10), nullable=False)
    expected_student_count = Column(Integer)
    lecture_pattern = Column(String(10))
    lab_pattern = Column(String(10))
    
    course = relationship("Course", back_populates="offerings")
    professor = relationship("Professor", back_populates="course_offerings")
    schedules = relationship("GeneratedSchedule", back_populates="offering")

class GeneratedSchedule(Base):
    __tablename__ = "generated_schedules"
    schedule_id = Column(Integer, primary_key=True)
    offering_id = Column(Integer, ForeignKey("course_offerings.offering_id"), nullable=False)
    room_id = Column(Integer, ForeignKey("rooms.room_id"), nullable=False)
    day_of_week = Column(Enum('Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'), nullable=False)
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)
    timeslot_id = Column(Integer, ForeignKey("timeslots.timeslot_id"))
    meeting_type = Column(Enum('lecture','lab','seminar','tutorial'), nullable=False)
    meeting_pattern = Column(String(10))
    schedule_source = Column(Enum('automated','manual'), nullable=False)
    solver_run_id = Column(Integer, ForeignKey("solver_runs.solver_run_id"))
    
    offering = relationship("CourseOffering", back_populates="schedules")
    room = relationship("Room", back_populates="generated_schedules")
```

### 1.4 Database Connection

Create `app/database.py`:

```python
import os
from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "password")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "3306")
DB_NAME = os.getenv("DB_NAME", "scheduling_system")

DATABASE_URL = f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
```

### 1.5 FastAPI Main Application

Create `app/main.py`:

```python
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.routers import departments, professors, rooms, timeslots, courses, offerings, scheduler

app = FastAPI(title="Scheduling System API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routers
app.include_router(departments.router, prefix="/api/departments", tags=["departments"])
app.include_router(professors.router, prefix="/api/professors", tags=["professors"])
app.include_router(rooms.router, prefix="/api/rooms", tags=["rooms"])
app.include_router(timeslots.router, prefix="/api/timeslots", tags=["timeslots"])
app.include_router(courses.router, prefix="/api/courses", tags=["courses"])
app.include_router(offerings.router, prefix="/api/offerings", tags=["offerings"])
app.include_router(scheduler.router, prefix="/api/scheduler", tags=["scheduler"])

@app.get("/health")
def health_check():
    return {"status": "ok"}
```

### 1.6 Example Router (Departments)

Create `app/routers/departments.py`:

```python
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List
from app.database import get_db
from app import models, schemas

router = APIRouter()

@router.get("", response_model=List[schemas.DepartmentResponse])
def list_departments(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    departments = db.query(models.Department).offset(skip).limit(limit).all()
    return departments

@router.get("/{department_id}", response_model=schemas.DepartmentResponse)
def get_department(department_id: str, db: Session = Depends(get_db)):
    dept = db.query(models.Department).filter(models.Department.department_id == department_id).first()
    if not dept:
        raise HTTPException(status_code=404, detail="Department not found")
    return dept

@router.post("", response_model=schemas.DepartmentResponse)
def create_department(dept: schemas.DepartmentCreate, db: Session = Depends(get_db)):
    db_dept = models.Department(**dept.dict())
    db.add(db_dept)
    db.commit()
    db.refresh(db_dept)
    return db_dept

@router.get("/{department_id}/courses", response_model=List[schemas.CourseResponse])
def get_department_courses(department_id: str, db: Session = Depends(get_db)):
    course_departments = db.query(models.CourseDepartment).filter(
        models.CourseDepartment.department_id == department_id
    ).all()
    return [cd.course for cd in course_departments]
```

### 1.7 Requirements

Create `requirements.txt`:

```
fastapi==0.104.1
uvicorn[standard]==0.24.0
sqlalchemy==2.0.23
pymysql==1.1.0
cryptography>=42.0.0
pydantic==2.5.0
pydantic-settings==2.1.0
pydantic[email]==2.5.0
python-dotenv==1.0.0
clingo==5.8.0
pulp==3.3.0
pandas==2.1.3
openpyxl==3.1.2
python-multipart==0.0.6
```

---

## Part 2: Frontend (React/TypeScript)

### 2.1 Project Structure

```
frontend/
├── src/
│   ├── main.tsx          # React entry point
│   ├── App.tsx           # Main app with routing
│   ├── index.css         # Global styles + Tailwind
│   ├── api/
│   │   ├── client.ts     # Axios instance
│   │   ├── endpoints.ts  # API functions
│   │   └── types.ts      # TypeScript interfaces
│   ├── components/
│   │   ├── DataTable.tsx # Reusable table component
│   │   ├── FormModal.tsx # Reusable form modal
│   │   └── Navbar.tsx
│   └── pages/
│       ├── Dashboard.tsx
│       ├── Courses.tsx
│       ├── Professors.tsx
│       ├── Rooms.tsx
│       ├── Scheduler.tsx
│       └── ...
├── package.json
├── vite.config.ts
├── tailwind.config.js
└── tsconfig.json
```

### 2.2 Initialize Project

```bash
npm create vite@latest frontend -- --template react-ts
cd frontend
npm install react-router-dom axios zustand @tanstack/react-table lucide-react recharts date-fns clsx
npm install -D tailwindcss postcss autoprefixer
npx tailwindcss init -p
```

### 2.3 API Client

Create `src/api/client.ts`:

```typescript
import axios from 'axios'

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api'

const axiosInstance = axios.create({
  baseURL: API_BASE_URL,
  headers: { 'Content-Type': 'application/json' },
})

export default axiosInstance
```

### 2.4 API Types

Create `src/api/types.ts`:

```typescript
export interface Department {
  id: string
  department_code: string
  department_name: string
}

export interface Professor {
  id: number
  employee_id: string
  first_name: string
  last_name: string
  department_id: string
}

export interface Room {
  id: number
  room_code: string
  room_name: string
  capacity: number
  is_lab: boolean
}

export interface Course {
  id: number
  course_code: string
  course_name: string
  year_level: number
  units: number
  lecture_hours: number
  lab_hours: number
}

export interface SolverRun {
  solver_run_id: number
  academic_year: number
  semester: number
  solver_type: string
  status: 'pending' | 'running' | 'completed' | 'failed'
  error_message?: string
}
```

### 2.5 Main App with Routing

Create `src/App.tsx`:

```tsx
import { BrowserRouter, Routes, Route, Link } from 'react-router-dom'
import Dashboard from './pages/Dashboard'
import Courses from './pages/Courses'
import Scheduler from './pages/Scheduler'

export default function App() {
  return (
    <BrowserRouter>
      <div className="min-h-screen bg-gray-100">
        <nav className="bg-white shadow p-4">
          <div className="flex gap-6">
            <Link to="/" className="font-bold text-blue-600">Dashboard</Link>
            <Link to="/courses" className="text-gray-600 hover:text-blue-600">Courses</Link>
            <Link to="/scheduler" className="text-gray-600 hover:text-blue-600">Scheduler</Link>
          </div>
        </nav>
        
        <main className="p-6">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/courses" element={<Courses />} />
            <Route path="/scheduler" element={<Scheduler />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  )
}
```

---

## Part 3: LP Solver (PuLP/CBC)

### 3.1 Overview

The Linear Programming solver uses PuLP with CBC to solve the scheduling problem as an integer linear program (ILP).

### 3.2 Decision Variables

```python
import pulp as lp

# x[offering_id, meeting_type, room_id, timeslot_id] = 1 if assigned
x = {}
for off in offerings:
    for room in candidate_rooms:
        for ts in candidate_timeslots:
            for mtype in ['lecture', 'lab']:
                key = (off.offering_id, mtype, room.room_id, ts.timeslot_id)
                x[key] = lp.LpVariable(f"x_{key}", cat='Binary')
```

### 3.3 Constraints

```python
model = lp.LpProblem("CourseScheduling", lp.LpMinimize)

# HC1: Each meeting must be assigned exactly once
for off in offerings:
    for mtype in ['lecture', 'lab']:
        vars_for_meeting = [x[k] for k in x if k[0] == off.offering_id and k[1] == mtype]
        if vars_for_meeting:
            model += lp.lpSum(vars_for_meeting) == 1

# HC2: Room cannot be double-booked
for room in rooms:
    for ts in timeslots:
        vars_for_room_ts = [x[k] for k in x if k[2] == room.room_id and k[3] == ts.timeslot_id]
        if vars_for_room_ts:
            model += lp.lpSum(vars_for_room_ts) <= 1

# HC3: Professor cannot be double-booked
for prof_id in professor_ids:
    for ts in timeslots:
        vars_for_prof_ts = [x[k] for k in x 
                           if offerings_by_id[k[0]].professor_id == prof_id and k[3] == ts.timeslot_id]
        if vars_for_prof_ts:
            model += lp.lpSum(vars_for_prof_ts) <= 1

# HC7: No three consecutive classes for professor
for prof_id in professor_ids:
    for t1, t2, t3 in consecutive_triplets:
        vars_for_triplet = []
        for ts_id in [t1, t2, t3]:
            vars_for_triplet += [x[k] for k in x 
                                 if offerings_by_id[k[0]].professor_id == prof_id and k[3] == ts_id]
        if vars_for_triplet:
            model += lp.lpSum(vars_for_triplet) <= 2
```

### 3.4 Solving

```python
solver = lp.PULP_CBC_CMD(msg=False, timeLimit=300)
status = model.solve(solver)

if lp.LpStatus[status] in ('Optimal', 'Feasible'):
    for k, var in x.items():
        if var.value() == 1:
            off_id, mtype, room_id, ts_id = k
            schedule = models.GeneratedSchedule(
                offering_id=off_id,
                room_id=room_id,
                timeslot_id=ts_id,
                meeting_type=mtype,
                schedule_source='automated'
            )
            db.add(schedule)
    db.commit()
```

---

## Part 4: ASP Solver (Clingo)

### 4.1 Overview

Answer Set Programming (ASP) using Clingo provides a declarative approach where the problem is encoded as logic rules and constraints.

### 4.2 Facts Generation (Python → ASP)

```python
facts = []

# Meetings
for off in offerings:
    prof_key = off.professor_id or (1_000_000 + off.offering_id)
    students = off.expected_student_count or 0
    section_key = section_to_key[off.section_id]
    
    if off.course.lecture_hours > 0:
        facts.append(f"meeting({off.offering_id},lecture,{prof_key},{students},{section_key},0).")
    if off.course.lab_hours > 0:
        facts.append(f"meeting({off.offering_id},lab,{prof_key},{students},{section_key},0).")

# Rooms
for room in rooms:
    is_lab = 1 if room.is_lab else 0
    facts.append(f"room({room.room_id},{room.capacity},{is_lab}).")

# Timeslots
for ts in timeslots:
    facts.append(f'ts({ts.timeslot_id},"{ts.day_of_week}",{start_mins},{end_mins}).')

# Overlapping timeslots
for t1, t2 in overlapping_pairs:
    facts.append(f"overlap({t1},{t2}).")

# Adjacent timeslots
for t1, t2 in adjacent_pairs:
    facts.append(f"adj({t1},{t2}).")

# Candidate rooms/timeslots per meeting
for off_id, mtype in meeting_keys:
    for room_id in candidate_rooms[off_id, mtype]:
        facts.append(f"cand_room({off_id},{mtype},{room_id}).")
    for ts_id in candidate_timeslots[off_id, mtype]:
        facts.append(f"cand_time({off_id},{mtype},{ts_id}).")
```

### 4.3 ASP Program (Rules)

```prolog
% Generator: Choose exactly one room and timeslot for each meeting
1 { choose_room(O,M,R) : cand_room(O,M,R) } 1 :- meeting(O,M,_,_,_,_).
1 { choose_time(O,M,T) : cand_time(O,M,T) } 1 :- meeting(O,M,_,_,_,_).

% Derive assignment
assign(O,M,T,R) :- choose_room(O,M,R), choose_time(O,M,T).

% HC2: No room double-booking
:- assign(O1,M1,T,R), assign(O2,M2,T,R), O1 < O2.

% HC3: No professor double-booking
:- meeting(O1,M1,P,_,_,_), meeting(O2,M2,P,_,_,_), 
   assign(O1,M1,T,_), assign(O2,M2,T,_), O1 < O2.

% HC7: No three consecutive classes for professor
triple(T1,T2,T3) :- adj(T1,T2), adj(T2,T3).
:- triple(T1,T2,T3), assign(O1,M1,T1,_), assign(O2,M2,T2,_), assign(O3,M3,T3,_),
   meeting(O1,M1,P,_,_,_), meeting(O2,M2,P,_,_,_), meeting(O3,M3,P,_,_,_).

% HC9: No two consecutive lab meetings
:- adj(T1,T2), assign(O1,lab,T1,_), assign(O2,lab,T2,_),
   meeting(O1,lab,P,_,_,_), meeting(O2,lab,P,_,_,_), O1 != O2.

% Soft constraints (weak constraints)
:~ assign(O,M,T,_), meeting(O,M,P,_,_,_), pref(P,_), not pref(P,T). [10@1,O,M,T]

#show assign/4.
```

### 4.4 Running Clingo

```python
import subprocess
import json

program = "\n".join(facts + rules)

result = subprocess.run(
    [sys.executable, "-m", "clingo", "--warn=none", "--outf=2", "--opt-mode=opt", "-"],
    input=program,
    text=True,
    capture_output=True,
    timeout=1200
)

data = json.loads(result.stdout)
witnesses = data.get("Call", [{}])[0].get("Witnesses", [])

if witnesses:
    atoms = witnesses[-1].get("Value", [])
    for atom in atoms:
        match = re.match(r"assign\((\d+),(lecture|lab),(\d+),(\d+)\)", atom)
        if match:
            off_id, mtype, ts_id, room_id = match.groups()
            # Create schedule entry
```

---

## Docker Deployment

### docker-compose.yml

```yaml
services:
  db:
    image: mysql:8.0
    environment:
      MYSQL_ROOT_PASSWORD: password
      MYSQL_DATABASE: scheduling_system
    ports:
      - "3307:3306"
    volumes:
      - mysql_data:/var/lib/mysql
      - ./database/schema.sql:/docker-entrypoint-initdb.d/01-schema.sql:ro

  backend:
    build: ./backend
    environment:
      DB_HOST: db
      DB_PORT: "3306"
      DB_PASSWORD: password
    ports:
      - "8000:8000"
    depends_on:
      db:
        condition: service_healthy

  frontend:
    build: ./frontend
    environment:
      VITE_API_BASE_URL: http://localhost:8000/api
    ports:
      - "5173:5173"

volumes:
  mysql_data:
```

---

## Constraint Reference

| Code | Type | Description |
|------|------|-------------|
| HC1 | Hard | Each meeting must be scheduled exactly once |
| HC2 | Hard | Room cannot be double-booked |
| HC3 | Hard | Professor cannot be double-booked |
| HC4 | Hard | Room capacity must accommodate students |
| HC5 | Hard | Lab meetings require lab rooms |
| HC7 | Hard | No three consecutive classes for professor |
| HC8 | Hard | No three consecutive classes for section |
| HC9 | Hard | No two consecutive lab meetings |
| HC18 | Hard | Section cannot have overlapping classes |
| SC1 | Soft | Professor preferred timeslots |
| SC3 | Soft | Custodian availability |

---

## Summary

This tutorial covered:

1. **Backend**: FastAPI + SQLAlchemy + Pydantic with 17-table schema
2. **Frontend**: React + Vite + TailwindCSS with type-safe API client
3. **LP Solver**: PuLP/CBC for integer linear programming approach
4. **ASP Solver**: Clingo for declarative logic programming approach

Both solvers enforce the same hard constraints but use different paradigms. LP is generally faster for moderate problem sizes, while ASP provides more natural constraint expression.
