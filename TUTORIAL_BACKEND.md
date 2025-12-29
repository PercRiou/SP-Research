# Backend Development Tutorial (FastAPI/Python)

A comprehensive guide to building the scheduling system backend from scratch.

---

## Table of Contents

1. [Project Setup](#1-project-setup)
2. [Database Design](#2-database-design)
3. [SQLAlchemy Models](#3-sqlalchemy-models)
4. [Pydantic Schemas](#4-pydantic-schemas)
5. [API Routers](#5-api-routers)
6. [Validation System](#6-validation-system)
7. [Testing](#7-testing)

---

## 1. Project Setup

### 1.1 Directory Structure

```
backend/
├── app/
│   ├── __init__.py
│   ├── main.py              # FastAPI application entry
│   ├── database.py          # Database connection
│   ├── models.py            # SQLAlchemy ORM models
│   ├── schemas.py           # Pydantic schemas
│   ├── validators.py        # Schedule validation
│   ├── routers/
│   │   ├── __init__.py
│   │   ├── departments.py
│   │   ├── professors.py
│   │   ├── rooms.py
│   │   ├── timeslots.py
│   │   ├── courses.py
│   │   ├── offerings.py
│   │   ├── curriculum.py
│   │   ├── custodians.py
│   │   ├── scheduler.py     # Solver integration
│   │   ├── schedules.py
│   │   ├── manual_upload.py
│   │   └── violations.py
│   ├── solvers/
│   │   ├── __init__.py
│   │   ├── asp_solver.py    # ASP implementation (clingo)
│   │   ├── lp_solver.py     # LP implementation (PuLP/CBC)
│   │   └── shared.py        # Shared utilities
│   └── utils/
│       └── solver_mapping.py
├── tests/
│   └── test_solver_mapping.py
├── seed_data/               # CSV seed files
├── apply_course_timeslots_policy.py  # Optional DB policy to reduce solver search space
├── ensure_violation_rules.py         # Canonical HC*/SC* (and legacy) rule registry
├── run_server.ps1           # Windows-friendly backend runner
├── run_server.bat           # Windows-friendly backend runner
├── seed_database.py         # Small example dataset
├── seed_cpe_ece_sample.py   # Realistic CPE/ECE dataset from CSVs
├── seed_large_data.py       # Stress-test dataset
├── requirements.txt
├── Dockerfile
├── .env.example
└── README.md
```

### 1.2 Dependencies (requirements.txt)

```
# Web Framework
fastapi==0.104.1
uvicorn[standard]==0.24.0

# Database
sqlalchemy==2.0.23
pymysql==1.1.2
cryptography>=42.0.0

# Validation & Settings
pydantic==2.5.0
pydantic-settings==2.1.0
pydantic[email]==2.5.0
python-dotenv==1.0.0

# Solvers
clingo==5.8.0
pulp==3.3.0

# Data Processing
pandas==2.1.3
openpyxl==3.1.2

# File Upload
python-multipart==0.0.21

# Authentication (optional)
passlib[bcrypt]==1.7.4

# Testing
pytest==8.4.2
```

### 1.3 Environment Variables (.env)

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
CORS_ORIGINS=http://localhost:5173,http://localhost:3000

# Uploads (manual schedule validation)
UPLOAD_DIRECTORY=./uploads
```

### 1.4 Dockerfile

```dockerfile
FROM python:3.12-slim

WORKDIR /app/backend

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ .

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
```

---

## 2. Database Design

### 2.1 Entity Relationship Diagram

```
┌─────────────┐     ┌─────────────────┐     ┌─────────────┐
│ departments │────<│ course_depts    │>────│   courses   │
└─────────────┘     └─────────────────┘     └──────┬──────┘
       │                                           │
       │            ┌─────────────────┐           │
       └───────────<│   professors    │           │
                    └────────┬────────┘           │
                             │                    │
                    ┌────────▼────────┐          │
                    │  prof_timeslots │          │
                    └────────┬────────┘          │
                             │                    │
┌─────────────┐     ┌────────▼────────┐   ┌──────▼──────┐
│  timeslots  │────<│course_offerings │>──│  curriculum │
└─────────────┘     └────────┬────────┘   │  _versions  │
                             │            └─────────────┘
┌─────────────┐     ┌────────▼────────┐
│    rooms    │────<│  gen_schedules  │
└─────────────┘     └────────┬────────┘
       │                     │
┌──────▼──────┐     ┌────────▼────────┐
│  custodians │     │sched_violations │
└─────────────┘     └────────┬────────┘
                             │
                    ┌────────▼────────┐
                    │violation_rules  │
                    └─────────────────┘
```

### 2.2 Complete Schema (18 Tables)

```sql
-- ============================================================================
-- 1. DEPARTMENTS
-- ============================================================================
CREATE TABLE departments (
  department_id VARCHAR(10) PRIMARY KEY,
  department_code VARCHAR(10) NOT NULL UNIQUE,
  department_name VARCHAR(100) NOT NULL,
  description TEXT,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ============================================================================
-- 2. PROFESSORS
-- ============================================================================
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
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  FOREIGN KEY (department_id) REFERENCES departments(department_id) ON DELETE RESTRICT,
  INDEX idx_department (department_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ============================================================================
-- 3. TIMESLOTS
-- ============================================================================
CREATE TABLE timeslots (
  timeslot_id INT AUTO_INCREMENT PRIMARY KEY,
  day_of_week ENUM('Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday') NOT NULL,
  start_time TIME NOT NULL,
  end_time TIME NOT NULL,
  duration_hours DECIMAL(5,2) NOT NULL,
  is_blocked TINYINT(1) NOT NULL DEFAULT 0,
  notes TEXT,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY unique_timeslot (day_of_week, start_time, end_time),
  INDEX idx_day (day_of_week),
  INDEX idx_is_blocked (is_blocked)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ============================================================================
-- 4. PROFESSOR_TIMESLOTS (Availability Constraints)
-- ============================================================================
CREATE TABLE professor_timeslots (
  professor_timeslot_id INT AUTO_INCREMENT PRIMARY KEY,
  professor_id INT NOT NULL,
  timeslot_id INT NOT NULL,
  constraint_type ENUM('fixed','preferred','forbidden') NOT NULL,
  notes TEXT,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (professor_id) REFERENCES professors(professor_id) ON DELETE CASCADE,
  FOREIGN KEY (timeslot_id) REFERENCES timeslots(timeslot_id) ON DELETE CASCADE,
  UNIQUE KEY unique_prof_timeslot (professor_id, timeslot_id),
  INDEX idx_professor (professor_id),
  INDEX idx_constraint_type (constraint_type)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ============================================================================
-- 5. CUSTODIANS (Lab Technicians)
-- ============================================================================
CREATE TABLE custodians (
  custodian_id INT AUTO_INCREMENT PRIMARY KEY,
  employee_id VARCHAR(20) NOT NULL UNIQUE,
  first_name VARCHAR(50) NOT NULL,
  last_name VARCHAR(50) NOT NULL,
  email VARCHAR(100),
  department_id VARCHAR(10),
  work_start_time TIME NOT NULL,
  work_end_time TIME NOT NULL,
  max_daily_hours DECIMAL(5,2) NOT NULL DEFAULT 8.00,
  notes TEXT,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  FOREIGN KEY (department_id) REFERENCES departments(department_id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ============================================================================
-- 6. ROOMS
-- ============================================================================
CREATE TABLE rooms (
  room_id INT AUTO_INCREMENT PRIMARY KEY,
  room_code VARCHAR(20) NOT NULL UNIQUE,
  room_name VARCHAR(100) NOT NULL,
  capacity INT NOT NULL,
  is_lab TINYINT(1) NOT NULL DEFAULT 0,
  custodian_id INT,
  notes TEXT,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  FOREIGN KEY (custodian_id) REFERENCES custodians(custodian_id) ON DELETE SET NULL,
  INDEX idx_is_lab (is_lab),
  INDEX idx_capacity (capacity)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ============================================================================
-- 7. ROOM_DEPARTMENT (Many-to-Many)
-- ============================================================================
CREATE TABLE room_department (
  room_department_id INT AUTO_INCREMENT PRIMARY KEY,
  room_id INT NOT NULL,
  department_id VARCHAR(10) NOT NULL,
  is_primary TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (room_id) REFERENCES rooms(room_id) ON DELETE CASCADE,
  FOREIGN KEY (department_id) REFERENCES departments(department_id) ON DELETE CASCADE,
  UNIQUE KEY unique_room_dept (room_id, department_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ============================================================================
-- 8. CURRICULUM_VERSIONS
-- ============================================================================
CREATE TABLE curriculum_versions (
  curriculum_version_id INT AUTO_INCREMENT PRIMARY KEY,
  department_id VARCHAR(10) NOT NULL,
  version_year INT NOT NULL,
  applicable_years VARCHAR(50),
  active_from DATE NOT NULL,
  active_until DATE,
  description TEXT,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  FOREIGN KEY (department_id) REFERENCES departments(department_id) ON DELETE CASCADE,
  UNIQUE KEY unique_curriculum (department_id, version_year, active_from)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ============================================================================
-- 9. COURSES
-- ============================================================================
CREATE TABLE courses (
  course_id INT AUTO_INCREMENT PRIMARY KEY,
  course_code VARCHAR(20) NOT NULL UNIQUE,
  course_name VARCHAR(100) NOT NULL,
  year_level INT NOT NULL,
  is_lab TINYINT(1) NOT NULL DEFAULT 0,
  units INT NOT NULL,
  lecture_hours INT NOT NULL,
  lab_hours INT NOT NULL DEFAULT 0,
  description TEXT,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  INDEX idx_year_level (year_level),
  INDEX idx_course_code (course_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ============================================================================
-- 10. COURSE_DEPARTMENTS (Many-to-Many)
-- ============================================================================
CREATE TABLE course_departments (
  course_department_id INT AUTO_INCREMENT PRIMARY KEY,
  course_id INT NOT NULL,
  department_id VARCHAR(10) NOT NULL,
  is_primary TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (course_id) REFERENCES courses(course_id) ON DELETE CASCADE,
  FOREIGN KEY (department_id) REFERENCES departments(department_id) ON DELETE CASCADE,
  UNIQUE KEY unique_course_dept (course_id, department_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ============================================================================
-- 11. COURSE_OFFERINGS
-- ============================================================================
CREATE TABLE course_offerings (
  offering_id INT AUTO_INCREMENT PRIMARY KEY,
  course_id INT NOT NULL,
  professor_id INT,
  is_professor_locked TINYINT(1) NOT NULL DEFAULT 1,
  locked_lecture_room_id INT,
  locked_lecture_timeslot_id INT,
  locked_lab_room_id INT,
  locked_lab_timeslot_id INT,
  lecture_pattern VARCHAR(10),
  lab_pattern VARCHAR(10),
  curriculum_version_id INT NOT NULL,
  curriculum_note TEXT,
  academic_year INT NOT NULL,
  semester INT NOT NULL,
  section_id VARCHAR(10) NOT NULL,
  expected_student_count INT,
  notes TEXT,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  FOREIGN KEY (course_id) REFERENCES courses(course_id) ON DELETE RESTRICT,
  FOREIGN KEY (professor_id) REFERENCES professors(professor_id) ON DELETE RESTRICT,
  FOREIGN KEY (locked_lecture_room_id) REFERENCES rooms(room_id) ON DELETE SET NULL,
  FOREIGN KEY (locked_lecture_timeslot_id) REFERENCES timeslots(timeslot_id) ON DELETE SET NULL,
  FOREIGN KEY (locked_lab_room_id) REFERENCES rooms(room_id) ON DELETE SET NULL,
  FOREIGN KEY (locked_lab_timeslot_id) REFERENCES timeslots(timeslot_id) ON DELETE SET NULL,
  FOREIGN KEY (curriculum_version_id) REFERENCES curriculum_versions(curriculum_version_id) ON DELETE RESTRICT,
  UNIQUE KEY unique_offering (course_id, academic_year, semester, section_id),
  INDEX idx_academic_year_semester (academic_year, semester)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ============================================================================
-- 12. COURSE_TIMESLOTS (Course-specific time restrictions)
-- ============================================================================
CREATE TABLE course_timeslots (
  course_timeslot_id INT AUTO_INCREMENT PRIMARY KEY,
  course_id INT NOT NULL,
  timeslot_id INT NOT NULL,
  meeting_type ENUM('lecture','lab','seminar','tutorial') NOT NULL,
  is_required TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (course_id) REFERENCES courses(course_id) ON DELETE CASCADE,
  FOREIGN KEY (timeslot_id) REFERENCES timeslots(timeslot_id) ON DELETE CASCADE,
  UNIQUE KEY unique_course_timeslot (course_id, timeslot_id, meeting_type)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ============================================================================
-- 13. VIOLATION_RULES
-- ============================================================================
CREATE TABLE violation_rules (
  rule_id INT AUTO_INCREMENT PRIMARY KEY,
  rule_code VARCHAR(30) NOT NULL UNIQUE,
  rule_name VARCHAR(100) NOT NULL,
  constraint_type ENUM('hard','soft') NOT NULL,
  penalty_points INT DEFAULT 0,
  description TEXT,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  INDEX idx_constraint_type (constraint_type),
  INDEX idx_rule_code (rule_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ============================================================================
-- 14. SOLVER_RUNS
-- ============================================================================
CREATE TABLE solver_runs (
  solver_run_id INT AUTO_INCREMENT PRIMARY KEY,
  academic_year INT NOT NULL,
  semester INT NOT NULL,
  solver_type VARCHAR(50) NOT NULL,
  run_timestamp DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  solver_time_seconds DECIMAL(10,2),
  total_violations INT DEFAULT 0,
  total_penalty_points INT DEFAULT 0,
  status ENUM('pending','running','completed','failed') NOT NULL DEFAULT 'pending',
  error_message TEXT,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  INDEX idx_academic_year_semester (academic_year, semester),
    INDEX idx_status (status),
    INDEX idx_run_timestamp (run_timestamp)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ============================================================================
-- 15. MANUAL_SCHEDULE_UPLOADS
-- ============================================================================
CREATE TABLE manual_schedule_uploads (
  upload_id INT AUTO_INCREMENT PRIMARY KEY,
  filename VARCHAR(255) NOT NULL,
  uploaded_by VARCHAR(100),
  upload_timestamp DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  academic_year INT NOT NULL,
  semester INT NOT NULL,
  total_entries INT DEFAULT 0,
  total_violations INT DEFAULT 0,
  total_penalty_points INT DEFAULT 0,
  validation_status ENUM('pending','validated','invalid') NOT NULL DEFAULT 'pending',
  error_summary TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_academic_year_semester (academic_year, semester),
    INDEX idx_validation_status (validation_status),
    INDEX idx_upload_timestamp (upload_timestamp)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ============================================================================
-- 16. GENERATED_SCHEDULES
-- ============================================================================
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
  meeting_instance INT NOT NULL DEFAULT 1,
  schedule_source ENUM('automated','manual') NOT NULL,
  soft_violation_count INT DEFAULT 0,
  solver_run_id INT,
  upload_id INT,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  FOREIGN KEY (offering_id) REFERENCES course_offerings(offering_id) ON DELETE CASCADE,
  FOREIGN KEY (room_id) REFERENCES rooms(room_id) ON DELETE RESTRICT,
  FOREIGN KEY (timeslot_id) REFERENCES timeslots(timeslot_id) ON DELETE SET NULL,
  FOREIGN KEY (solver_run_id) REFERENCES solver_runs(solver_run_id) ON DELETE SET NULL,
  FOREIGN KEY (upload_id) REFERENCES manual_schedule_uploads(upload_id) ON DELETE SET NULL,
  INDEX idx_offering (offering_id),
  INDEX idx_room (room_id),
    INDEX idx_day_time (day_of_week, start_time),
    INDEX idx_source (schedule_source),
    INDEX idx_solver_run (solver_run_id),
    INDEX idx_upload (upload_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ============================================================================
-- 17. SCHEDULE_VIOLATIONS
-- ============================================================================
CREATE TABLE schedule_violations (
  violation_id INT AUTO_INCREMENT PRIMARY KEY,
  schedule_id INT NOT NULL,
  rule_id INT NOT NULL,
  violation_details TEXT,
  detected_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (schedule_id) REFERENCES generated_schedules(schedule_id) ON DELETE CASCADE,
  FOREIGN KEY (rule_id) REFERENCES violation_rules(rule_id) ON DELETE RESTRICT,
  INDEX idx_schedule (schedule_id),
    INDEX idx_rule (rule_id),
    INDEX idx_detected_at (detected_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ============================================================================
-- 18. UNMATCHED_SOLVER_ENTRIES
-- ============================================================================
-- Tracks solver output items that could not be matched to database entities
CREATE TABLE unmatched_solver_entries (
    entry_id INT AUTO_INCREMENT PRIMARY KEY,
    solver_run_id INT NOT NULL,
    raw_data TEXT NOT NULL,
    reason VARCHAR(255) NOT NULL,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (solver_run_id) REFERENCES solver_runs(solver_run_id) ON DELETE CASCADE,
    INDEX idx_solver_run (solver_run_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

---

## 3. SQLAlchemy Models

### 3.1 Database Connection (database.py)

```python
"""
Database connection and session management
"""
import os
from sqlalchemy import create_engine
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

# Load from environment
DB_USER = os.getenv("DB_USER", "root")
DB_PASSWORD = os.getenv("DB_PASSWORD", "password")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "3306")
DB_NAME = os.getenv("DB_NAME", "scheduling_system")

DATABASE_URL = f"mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=20
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

def get_db():
    """Dependency that provides a database session"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
```

### 3.2 ORM Models (models.py)

```python
"""
SQLAlchemy ORM models for all 18 tables
"""
from sqlalchemy import (
    Column, Integer, String, Text, DateTime, Date, Time,
    Boolean, Enum, ForeignKey, Numeric, UniqueConstraint, Index
)
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base

# ============================================================================
# 1. DEPARTMENTS
# ============================================================================
class Department(Base):
    __tablename__ = "departments"
    
    department_id = Column(String(10), primary_key=True)
    department_code = Column(String(10), unique=True, nullable=False)
    department_name = Column(String(100), nullable=False)
    description = Column(Text)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relationships
    professors = relationship("Professor", back_populates="department")
    curriculum_versions = relationship("CurriculumVersion", back_populates="department")
    room_departments = relationship("RoomDepartment", back_populates="department")
    course_departments = relationship("CourseDepartment", back_populates="department")

# ============================================================================
# 2. PROFESSORS
# ============================================================================
class Professor(Base):
    __tablename__ = "professors"
    
    professor_id = Column(Integer, primary_key=True)
    employee_id = Column(String(20), unique=True, nullable=False)
    first_name = Column(String(50), nullable=False)
    last_name = Column(String(50), nullable=False)
    department_id = Column(String(10), ForeignKey("departments.department_id"), nullable=False)
    max_teaching_units = Column(Integer, default=15, nullable=False)
    min_teaching_units = Column(Integer, default=8, nullable=False)
    max_consecutive_classes = Column(Integer, default=3, nullable=False)
    notes = Column(Text)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relationships
    department = relationship("Department", back_populates="professors")
    timeslot_constraints = relationship("ProfessorTimeslot", back_populates="professor")
    course_offerings = relationship("CourseOffering", back_populates="professor")
    
    __table_args__ = (Index('idx_department', 'department_id'),)

# ============================================================================
# 3. TIMESLOTS
# ============================================================================
class Timeslot(Base):
    __tablename__ = "timeslots"
    
    timeslot_id = Column(Integer, primary_key=True)
    day_of_week = Column(
        Enum('Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday'),
        nullable=False
    )
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)
    duration_hours = Column(Numeric(5, 2), nullable=False)
    is_blocked = Column(Boolean, default=False, nullable=False)
    notes = Column(Text)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relationships
    professor_constraints = relationship("ProfessorTimeslot", back_populates="timeslot")
    course_timeslots = relationship("CourseTimeslot", back_populates="timeslot")
    generated_schedules = relationship("GeneratedSchedule", back_populates="timeslot")
    
    __table_args__ = (
        UniqueConstraint('day_of_week', 'start_time', 'end_time', name='unique_timeslot'),
        Index('idx_day', 'day_of_week'),
        Index('idx_is_blocked', 'is_blocked'),
    )

# ============================================================================
# 4. PROFESSOR_TIMESLOTS
# ============================================================================
class ProfessorTimeslot(Base):
    __tablename__ = "professor_timeslots"
    
    professor_timeslot_id = Column(Integer, primary_key=True)
    professor_id = Column(Integer, ForeignKey("professors.professor_id", ondelete="CASCADE"), nullable=False)
    timeslot_id = Column(Integer, ForeignKey("timeslots.timeslot_id", ondelete="CASCADE"), nullable=False)
    constraint_type = Column(Enum('fixed', 'preferred', 'forbidden'), nullable=False)
    notes = Column(Text)
    created_at = Column(DateTime, default=func.now())
    
    # Relationships
    professor = relationship("Professor", back_populates="timeslot_constraints")
    timeslot = relationship("Timeslot", back_populates="professor_constraints")
    
    __table_args__ = (
        UniqueConstraint('professor_id', 'timeslot_id', name='unique_prof_timeslot'),
    )

# ... Additional models for Custodian, Room, RoomDepartment,
# CurriculumVersion, Course, CourseDepartment, CourseOffering,
# CourseTimeslot, ViolationRule, SolverRun, ManualScheduleUpload,
# GeneratedSchedule, ScheduleViolation
```

---

## 4. Pydantic Schemas

### 4.1 Base Schemas

```python
"""
Pydantic schemas for request/response validation
"""
from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime, date, time

# ============================================================================
# DEPARTMENT SCHEMAS
# ============================================================================
class DepartmentBase(BaseModel):
    department_code: str = Field(..., max_length=10)
    department_name: str = Field(..., max_length=100)
    description: Optional[str] = None

class DepartmentCreate(DepartmentBase):
    department_id: str = Field(..., max_length=10)

class DepartmentResponse(DepartmentBase):
    department_id: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True

# ============================================================================
# PROFESSOR SCHEMAS
# ============================================================================
class ProfessorBase(BaseModel):
    employee_id: str = Field(..., max_length=20)
    first_name: str = Field(..., max_length=50)
    last_name: str = Field(..., max_length=50)
    department_id: str
    max_teaching_units: int = 15
    min_teaching_units: int = 8
    max_consecutive_classes: int = 3
    notes: Optional[str] = None

class ProfessorCreate(ProfessorBase):
    pass

class ProfessorResponse(ProfessorBase):
    professor_id: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True

# ============================================================================
# ROOM SCHEMAS
# ============================================================================
class RoomBase(BaseModel):
    room_code: str = Field(..., max_length=20)
    room_name: str = Field(..., max_length=100)
    capacity: int = Field(..., gt=0)
    is_lab: bool = False
    custodian_id: Optional[int] = None
    notes: Optional[str] = None

class RoomCreate(RoomBase):
    pass

class RoomResponse(RoomBase):
    room_id: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    
    class Config:
        from_attributes = True

# ============================================================================
# COURSE SCHEMAS
# ============================================================================
class CourseBase(BaseModel):
    course_code: str = Field(..., max_length=20)
    course_name: str = Field(..., max_length=100)
    year_level: int = Field(..., ge=1, le=5)
    is_lab: bool = False
    units: int = Field(..., ge=1)
    lecture_hours: int = Field(..., ge=0)
    lab_hours: int = Field(default=0, ge=0)
    description: Optional[str] = None

class CourseCreate(CourseBase):
    department_ids: List[str] = []

class CourseResponse(CourseBase):
    course_id: int
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    departments: Optional[List[str]] = None
    
    class Config:
        from_attributes = True

# ============================================================================
# SOLVER RUN SCHEMAS
# ============================================================================
class SolverRunCreate(BaseModel):
    academic_year: int
    semester: int = Field(..., ge=1, le=3)
    solver_type: str = Field(default="lp", pattern="^(lp|asp)$")
    time_limit_seconds: int = Field(default=300, ge=10, le=7200)

class SolverRunResponse(BaseModel):
    solver_run_id: int
    academic_year: int
    semester: int
    solver_type: str
    status: str
    error_message: Optional[str] = None
    solver_time_seconds: Optional[float] = None
    total_violations: int = 0
    total_penalty_points: int = 0
    run_timestamp: Optional[datetime] = None
    
    class Config:
        from_attributes = True
```

---

## 5. API Routers

### 5.1 Departments Router

```python
"""
Department API endpoints
"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from typing import List, Optional
from app.database import get_db
from app import models, schemas

router = APIRouter()

@router.get("", response_model=List[schemas.DepartmentResponse])
def list_departments(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db)
):
    """List all departments with pagination"""
    departments = db.query(models.Department).offset(skip).limit(limit).all()
    return departments

@router.get("/{department_id}", response_model=schemas.DepartmentResponse)
def get_department(department_id: str, db: Session = Depends(get_db)):
    """Get a specific department by ID"""
    dept = db.query(models.Department).filter(
        models.Department.department_id == department_id
    ).first()
    if not dept:
        raise HTTPException(status_code=404, detail="Department not found")
    return dept

@router.post("", response_model=schemas.DepartmentResponse, status_code=201)
def create_department(dept: schemas.DepartmentCreate, db: Session = Depends(get_db)):
    """Create a new department"""
    existing = db.query(models.Department).filter(
        models.Department.department_id == dept.department_id
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail="Department ID already exists")
    
    db_dept = models.Department(**dept.dict())
    db.add(db_dept)
    db.commit()
    db.refresh(db_dept)
    return db_dept

@router.put("/{department_id}", response_model=schemas.DepartmentResponse)
def update_department(
    department_id: str,
    dept: schemas.DepartmentBase,
    db: Session = Depends(get_db)
):
    """Update an existing department"""
    db_dept = db.query(models.Department).filter(
        models.Department.department_id == department_id
    ).first()
    if not db_dept:
        raise HTTPException(status_code=404, detail="Department not found")
    
    for key, value in dept.dict(exclude_unset=True).items():
        setattr(db_dept, key, value)
    
    db.commit()
    db.refresh(db_dept)
    return db_dept

@router.delete("/{department_id}", status_code=204)
def delete_department(department_id: str, db: Session = Depends(get_db)):
    """Delete a department"""
    db_dept = db.query(models.Department).filter(
        models.Department.department_id == department_id
    ).first()
    if not db_dept:
        raise HTTPException(status_code=404, detail="Department not found")
    
    db.delete(db_dept)
    db.commit()

@router.get("/{department_id}/courses", response_model=List[schemas.CourseResponse])
def get_department_courses(department_id: str, db: Session = Depends(get_db)):
    """Get all courses belonging to a department"""
    dept = db.query(models.Department).filter(
        models.Department.department_id == department_id
    ).first()
    if not dept:
        raise HTTPException(status_code=404, detail="Department not found")
    
    course_depts = db.query(models.CourseDepartment).filter(
        models.CourseDepartment.department_id == department_id
    ).all()
    
    return [cd.course for cd in course_depts if cd.course]

@router.get("/{department_id}/professors", response_model=List[schemas.ProfessorResponse])
def get_department_professors(department_id: str, db: Session = Depends(get_db)):
    """Get all professors in a department"""
    professors = db.query(models.Professor).filter(
        models.Professor.department_id == department_id
    ).all()
    return professors
```

### 5.2 Scheduler Router (Key Endpoints)

```python
"""
Scheduler API endpoints for running solvers
"""
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from typing import List
from app.database import get_db
from app import models, schemas

router = APIRouter()

@router.post("/run", response_model=schemas.SolverRunResponse)
def run_solver(
    request: schemas.SolverRunCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db)
):
    """
    Start a new solver run.
    
    - solver_type: 'lp' (Linear Programming) or 'asp' (Answer Set Programming)
    - Runs asynchronously in the background
    """
    # Create solver run record
    solver_run = models.SolverRun(
        academic_year=request.academic_year,
        semester=request.semester,
        solver_type=request.solver_type,
        status="pending"
    )
    db.add(solver_run)
    db.commit()
    db.refresh(solver_run)
    
    # Start background task
    if request.solver_type == "lp":
        background_tasks.add_task(
            _run_lp_solver_background,
            solver_run.solver_run_id,
            request.academic_year,
            request.semester,
            request.time_limit_seconds
        )
    else:
        background_tasks.add_task(
            _run_asp_solver_background,
            solver_run.solver_run_id,
            request.academic_year,
            request.semester,
            request.time_limit_seconds
        )
    
    solver_run.status = "running"
    db.commit()
    db.refresh(solver_run)
    
    return solver_run

@router.get("/runs", response_model=List[schemas.SolverRunResponse])
def list_solver_runs(
    academic_year: int = None,
    semester: int = None,
    status: str = None,
    limit: int = 50,
    db: Session = Depends(get_db)
):
    """List solver runs with optional filters"""
    query = db.query(models.SolverRun)
    
    if academic_year:
        query = query.filter(models.SolverRun.academic_year == academic_year)
    if semester:
        query = query.filter(models.SolverRun.semester == semester)
    if status:
        query = query.filter(models.SolverRun.status == status)
    
    return query.order_by(models.SolverRun.run_timestamp.desc()).limit(limit).all()

@router.get("/runs/{run_id}", response_model=schemas.SolverRunResponse)
def get_solver_run(run_id: int, db: Session = Depends(get_db)):
    """Get a specific solver run by ID"""
    run = db.query(models.SolverRun).filter(
        models.SolverRun.solver_run_id == run_id
    ).first()
    if not run:
        raise HTTPException(status_code=404, detail="Solver run not found")
    return run

@router.post("/runs/{run_id}/cancel")
def cancel_solver_run(run_id: int, db: Session = Depends(get_db)):
    """Cancel a running solver"""
    run = db.query(models.SolverRun).filter(
        models.SolverRun.solver_run_id == run_id
    ).first()
    if not run:
        raise HTTPException(status_code=404, detail="Solver run not found")
    if run.status != "running":
        raise HTTPException(status_code=400, detail="Can only cancel running solvers")
    
    run.status = "failed"
    run.error_message = "Cancelled by user"
    db.commit()
    
    return {"message": "Solver run cancelled"}
```

---

## 6. Validation System

### 6.1 Schedule Validator

```python
"""
Schedule validation system for checking constraint violations
"""
from sqlalchemy.orm import Session
from datetime import time as dt_time
from typing import List, Dict, Any
from app import models

class ScheduleValidator:
    """Validates schedule entries against hard and soft constraints"""
    
    def __init__(self, db: Session):
        self.db = db
        self._load_rules()
    
    def _load_rules(self):
        """Load violation rules from database"""
        rules = self.db.query(models.ViolationRule).all()
        self.rules = {r.rule_code: r for r in rules}
    
    def validate_schedule_entry(
        self,
        offering_id: int,
        room_id: int,
        day_of_week: str,
        start_time: dt_time,
        end_time: dt_time,
        timeslot_id: int,
        meeting_type: str,
        solver_run_id: int = None,
        exclude_schedule_id: int = None
    ) -> Dict[str, Any]:
        """
        Validate a single schedule entry against all constraints.
        
        Returns:
            {
                "valid": bool,
                "violations": [{"rule_code": str, "message": str}],
                "warnings": [{"rule_code": str, "message": str}]
            }
        """
        violations = []
        warnings = []
        
        offering = self.db.query(models.CourseOffering).filter(
            models.CourseOffering.offering_id == offering_id
        ).first()
        
        room = self.db.query(models.Room).filter(
            models.Room.room_id == room_id
        ).first()
        
        if not offering or not room:
            violations.append({
                "rule_code": "HC1",
                "message": "Invalid offering or room reference"
            })
            return {"valid": False, "violations": violations, "warnings": warnings}
        
        # HC2: Room Conflict
        room_conflicts = self._check_room_conflict(
            room_id, day_of_week, start_time, end_time, solver_run_id, exclude_schedule_id
        )
        violations.extend(room_conflicts)
        
        # HC3: Professor Conflict
        if offering.professor_id:
            prof_conflicts = self._check_professor_conflict(
                offering.professor_id, day_of_week, start_time, end_time,
                solver_run_id, exclude_schedule_id
            )
            violations.extend(prof_conflicts)
        
        # HC4: Room Capacity
        if offering.expected_student_count and room.capacity:
            if offering.expected_student_count > room.capacity:
                violations.append({
                    "rule_code": "HC4",
                    "message": f"Room capacity ({room.capacity}) < expected students ({offering.expected_student_count})"
                })
        
        # HC5: Lab Room Requirement
        if meeting_type == "lab" and not room.is_lab:
            violations.append({
                "rule_code": "HC5",
                "message": "Lab meeting assigned to non-lab room"
            })
        
        # SC1: Professor Preferred Timeslots (soft)
        if offering.professor_id and timeslot_id:
            pref_warning = self._check_professor_preference(
                offering.professor_id, timeslot_id
            )
            if pref_warning:
                warnings.append(pref_warning)
        
        # SC3: Custodian Availability (soft)
        if room.custodian_id:
            cust_warning = self._check_custodian_hours(
                room.custodian_id, start_time, end_time
            )
            if cust_warning:
                warnings.append(cust_warning)
        
        return {
            "valid": len(violations) == 0,
            "violations": violations,
            "warnings": warnings
        }
    
    def _check_room_conflict(
        self, room_id, day_of_week, start_time, end_time,
        solver_run_id, exclude_schedule_id
    ) -> List[Dict]:
        """Check for room double-booking"""
        query = self.db.query(models.GeneratedSchedule).filter(
            models.GeneratedSchedule.room_id == room_id,
            models.GeneratedSchedule.day_of_week == day_of_week
        )
        
        if solver_run_id:
            query = query.filter(
                models.GeneratedSchedule.solver_run_id == solver_run_id
            )
        if exclude_schedule_id:
            query = query.filter(
                models.GeneratedSchedule.schedule_id != exclude_schedule_id
            )
        
        conflicts = []
        for sched in query.all():
            if self._times_overlap(start_time, end_time, sched.start_time, sched.end_time):
                conflicts.append({
                    "rule_code": "HC2",
                    "message": f"Room conflict with schedule_id={sched.schedule_id}"
                })
        
        return conflicts
    
    def _times_overlap(self, a_start, a_end, b_start, b_end) -> bool:
        """Check if two time ranges overlap"""
        return not (a_end <= b_start or b_end <= a_start)
```

---

## 7. Testing

### 7.1 Test Configuration

```python
# tests/conftest.py
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app.main import app
from fastapi.testclient import TestClient

TEST_DATABASE_URL = "sqlite:///./test.db"

@pytest.fixture(scope="function")
def db_session():
    engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)

@pytest.fixture(scope="function")
def client(db_session):
    def override_get_db():
        yield db_session
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
```

### 7.2 API Tests

```python
# tests/test_departments.py
def test_create_department(client):
    response = client.post("/api/departments", json={
        "department_id": "CPE",
        "department_code": "CPE",
        "department_name": "Computer Engineering"
    })
    assert response.status_code == 201
    data = response.json()
    assert data["department_id"] == "CPE"

def test_list_departments(client):
    # Create test department
    client.post("/api/departments", json={
        "department_id": "CPE",
        "department_code": "CPE",
        "department_name": "Computer Engineering"
    })
    
    response = client.get("/api/departments")
    assert response.status_code == 200
    assert len(response.json()) >= 1

def test_get_department_not_found(client):
    response = client.get("/api/departments/NONEXISTENT")
    assert response.status_code == 404
```

---

## Summary

This backend tutorial covered:

1. **Project Setup** - Directory structure, dependencies, Docker
2. **Database Design** - 18-table schema with relationships
3. **SQLAlchemy Models** - ORM models with relationships
4. **Pydantic Schemas** - Request/response validation
5. **API Routers** - RESTful endpoints for all entities
6. **Validation System** - Constraint checking logic
7. **Testing** - pytest configuration and examples

The backend provides:
- RESTful API with FastAPI
- MySQL database with SQLAlchemy ORM
- Pydantic validation for type safety
- Background task support for solvers
- Comprehensive constraint validation
