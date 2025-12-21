"""
SQLAlchemy ORM models for all 17 tables
"""
from sqlalchemy import Column, Integer, String, Text, DateTime, Date, Time, Boolean, Enum, ForeignKey, Numeric, UniqueConstraint, Index
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from app.database import Base
from datetime import datetime, date, time
from typing import List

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
    professors = relationship("Professor", back_populates="department", cascade="all, delete-orphan")
    curriculum_versions = relationship("CurriculumVersion", back_populates="department", cascade="all, delete-orphan")
    room_departments = relationship("RoomDepartment", back_populates="department", cascade="all, delete-orphan")
    course_departments = relationship("CourseDepartment", back_populates="department", cascade="all, delete-orphan")


# ============================================================================
# 2. PROFESSORS
# ============================================================================
class Professor(Base):
    __tablename__ = "professors"
    
    professor_id = Column(Integer, primary_key=True)
    employee_id = Column(String(20), unique=True, nullable=False)
    first_name = Column(String(50), nullable=False)
    last_name = Column(String(50), nullable=False)
    department_id = Column(String(10), ForeignKey("departments.department_id", ondelete="RESTRICT"), nullable=False)
    max_teaching_units = Column(Integer, default=15)
    min_teaching_units = Column(Integer, default=8)
    max_consecutive_classes = Column(Integer, default=3)
    notes = Column(Text)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relationships
    department = relationship("Department", back_populates="professors")
    professor_timeslots = relationship("ProfessorTimeslot", back_populates="professor", cascade="all, delete-orphan")
    course_offerings = relationship("CourseOffering", back_populates="professor", cascade="all, delete-orphan")
    
    __table_args__ = (
        Index('idx_department', 'department_id'),
    )


# ============================================================================
# 3. TIMESLOTS
# ============================================================================
class Timeslot(Base):
    __tablename__ = "timeslots"
    
    timeslot_id = Column(Integer, primary_key=True)
    day_of_week = Column(Enum('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'), nullable=False)
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)
    duration_hours = Column(Numeric(5, 2), nullable=False)
    is_blocked = Column(Boolean, default=False)
    notes = Column(Text)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relationships
    professor_timeslots = relationship("ProfessorTimeslot", back_populates="timeslot", cascade="all, delete-orphan")
    course_timeslots = relationship("CourseTimeslot", back_populates="timeslot", cascade="all, delete-orphan")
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
    professor = relationship("Professor", back_populates="professor_timeslots")
    timeslot = relationship("Timeslot", back_populates="professor_timeslots")
    
    __table_args__ = (
        UniqueConstraint('professor_id', 'timeslot_id', name='unique_prof_timeslot'),
        Index('idx_professor', 'professor_id'),
        Index('idx_constraint_type', 'constraint_type'),
    )


# ============================================================================
# 5. CUSTODIANS
# ============================================================================
class Custodian(Base):
    __tablename__ = "custodians"
    
    custodian_id = Column(Integer, primary_key=True)
    employee_id = Column(String(20), unique=True, nullable=False)
    first_name = Column(String(50), nullable=False)
    last_name = Column(String(50), nullable=False)
    email = Column(String(100))
    department_id = Column(String(10), ForeignKey("departments.department_id", ondelete="SET NULL"))
    work_start_time = Column(Time, nullable=False)
    work_end_time = Column(Time, nullable=False)
    max_daily_hours = Column(Numeric(5, 2), default=8.00, nullable=False)
    notes = Column(Text)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relationships
    rooms = relationship("Room", back_populates="custodian")
    
    __table_args__ = (
        Index('idx_email', 'email'),
    )


# ============================================================================
# 6. ROOMS
# ============================================================================
class Room(Base):
    __tablename__ = "rooms"
    
    room_id = Column(Integer, primary_key=True)
    room_code = Column(String(20), unique=True, nullable=False)
    room_name = Column(String(100), nullable=False)
    capacity = Column(Integer, nullable=False)
    is_lab = Column(Boolean, default=False)
    custodian_id = Column(Integer, ForeignKey("custodians.custodian_id", ondelete="SET NULL"))
    notes = Column(Text)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relationships
    custodian = relationship("Custodian", back_populates="rooms")
    room_departments = relationship("RoomDepartment", back_populates="room", cascade="all, delete-orphan")
    generated_schedules = relationship("GeneratedSchedule", back_populates="room")
    
    __table_args__ = (
        Index('idx_is_lab', 'is_lab'),
        Index('idx_capacity', 'capacity'),
        Index('idx_custodian', 'custodian_id'),
    )


# ============================================================================
# 7. ROOM_DEPARTMENT
# ============================================================================
class RoomDepartment(Base):
    __tablename__ = "room_department"
    
    room_department_id = Column(Integer, primary_key=True)
    room_id = Column(Integer, ForeignKey("rooms.room_id", ondelete="CASCADE"), nullable=False)
    department_id = Column(String(10), ForeignKey("departments.department_id", ondelete="CASCADE"), nullable=False)
    is_primary = Column(Boolean, default=False)
    created_at = Column(DateTime, default=func.now())
    
    # Relationships
    room = relationship("Room", back_populates="room_departments")
    department = relationship("Department", back_populates="room_departments")
    
    __table_args__ = (
        UniqueConstraint('room_id', 'department_id', name='unique_room_dept'),
        Index('idx_department', 'department_id'),
        Index('idx_is_primary', 'is_primary'),
    )


# ============================================================================
# 8. CURRICULUM_VERSIONS
# ============================================================================
class CurriculumVersion(Base):
    __tablename__ = "curriculum_versions"
    
    curriculum_version_id = Column(Integer, primary_key=True)
    department_id = Column(String(10), ForeignKey("departments.department_id", ondelete="CASCADE"), nullable=False)
    version_year = Column(Integer, nullable=False)
    applicable_years = Column(String(50))
    active_from = Column(Date, nullable=False)
    active_until = Column(Date)
    description = Column(Text)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relationships
    department = relationship("Department", back_populates="curriculum_versions")
    course_offerings = relationship("CourseOffering", back_populates="curriculum_version", cascade="all, delete-orphan")
    
    __table_args__ = (
        UniqueConstraint('department_id', 'version_year', 'active_from', name='unique_curriculum'),
        Index('idx_department', 'department_id'),
        Index('idx_version_year', 'version_year'),
        Index('idx_active_from', 'active_from'),
    )


# ============================================================================
# 9. COURSES
# ============================================================================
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
    description = Column(Text)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relationships
    course_departments = relationship("CourseDepartment", back_populates="course", cascade="all, delete-orphan")
    course_offerings = relationship("CourseOffering", back_populates="course", cascade="all, delete-orphan")
    course_timeslots = relationship("CourseTimeslot", back_populates="course", cascade="all, delete-orphan")
    
    __table_args__ = (
        Index('idx_year_level', 'year_level'),
        Index('idx_is_lab', 'is_lab'),
        Index('idx_course_code', 'course_code'),
    )


# ============================================================================
# 10. COURSE_DEPARTMENTS
# ============================================================================
class CourseDepartment(Base):
    __tablename__ = "course_departments"
    
    course_department_id = Column(Integer, primary_key=True)
    course_id = Column(Integer, ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False)
    department_id = Column(String(10), ForeignKey("departments.department_id", ondelete="CASCADE"), nullable=False)
    is_primary = Column(Boolean, default=False)
    created_at = Column(DateTime, default=func.now())
    
    # Relationships
    course = relationship("Course", back_populates="course_departments")
    department = relationship("Department", back_populates="course_departments")
    
    __table_args__ = (
        UniqueConstraint('course_id', 'department_id', name='unique_course_dept'),
        Index('idx_department', 'department_id'),
        Index('idx_is_primary', 'is_primary'),
    )


# ============================================================================
# 11. COURSE_OFFERINGS
# ============================================================================
class CourseOffering(Base):
    __tablename__ = "course_offerings"
    
    offering_id = Column(Integer, primary_key=True)
    course_id = Column(Integer, ForeignKey("courses.course_id", ondelete="RESTRICT"), nullable=False)
    professor_id = Column(Integer, ForeignKey("professors.professor_id", ondelete="RESTRICT"))
    is_professor_locked = Column(Boolean, default=True, nullable=False)
    locked_lecture_room_id = Column(Integer, ForeignKey("rooms.room_id", ondelete="SET NULL"))
    locked_lecture_timeslot_id = Column(Integer, ForeignKey("timeslots.timeslot_id", ondelete="SET NULL"))
    locked_lab_room_id = Column(Integer, ForeignKey("rooms.room_id", ondelete="SET NULL"))
    locked_lab_timeslot_id = Column(Integer, ForeignKey("timeslots.timeslot_id", ondelete="SET NULL"))
    lecture_pattern = Column(String(10))
    lab_pattern = Column(String(10))
    curriculum_version_id = Column(Integer, ForeignKey("curriculum_versions.curriculum_version_id", ondelete="RESTRICT"), nullable=False)
    curriculum_note = Column(Text)
    academic_year = Column(Integer, nullable=False)
    semester = Column(Integer, nullable=False)
    section_id = Column(String(10), nullable=False)
    expected_student_count = Column(Integer)
    notes = Column(Text)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relationships
    course = relationship("Course", back_populates="course_offerings")
    professor = relationship("Professor", back_populates="course_offerings")
    curriculum_version = relationship("CurriculumVersion", back_populates="course_offerings")
    generated_schedules = relationship("GeneratedSchedule", back_populates="offering", cascade="all, delete-orphan")
    
    __table_args__ = (
        UniqueConstraint('course_id', 'academic_year', 'semester', 'section_id', name='unique_offering'),
        Index('idx_academic_year_semester', 'academic_year', 'semester'),
        Index('idx_professor', 'professor_id'),
        Index('idx_course', 'course_id'),
        Index('idx_curriculum', 'curriculum_version_id'),
    )


# ============================================================================
# 12. COURSE_TIMESLOTS
# ============================================================================
class CourseTimeslot(Base):
    __tablename__ = "course_timeslots"
    
    course_timeslot_id = Column(Integer, primary_key=True)
    course_id = Column(Integer, ForeignKey("courses.course_id", ondelete="CASCADE"), nullable=False)
    timeslot_id = Column(Integer, ForeignKey("timeslots.timeslot_id", ondelete="CASCADE"), nullable=False)
    meeting_type = Column(Enum('lecture', 'lab', 'seminar', 'tutorial'), nullable=False)
    is_required = Column(Boolean, default=False)
    created_at = Column(DateTime, default=func.now())
    
    # Relationships
    course = relationship("Course", back_populates="course_timeslots")
    timeslot = relationship("Timeslot", back_populates="course_timeslots")
    
    __table_args__ = (
        UniqueConstraint('course_id', 'timeslot_id', 'meeting_type', name='unique_course_timeslot'),
        Index('idx_course', 'course_id'),
        Index('idx_is_required', 'is_required'),
    )


# ============================================================================
# 13. VIOLATION_RULES
# ============================================================================
class ViolationRule(Base):
    __tablename__ = "violation_rules"
    
    rule_id = Column(Integer, primary_key=True)
    rule_code = Column(String(30), unique=True, nullable=False)
    rule_name = Column(String(100), nullable=False)
    constraint_type = Column(Enum('hard', 'soft'), nullable=False)
    penalty_points = Column(Integer, default=0)
    description = Column(Text)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relationships
    schedule_violations = relationship("ScheduleViolation", back_populates="rule")
    
    __table_args__ = (
        Index('idx_constraint_type', 'constraint_type'),
        Index('idx_rule_code', 'rule_code'),
    )


# ============================================================================
# 14. SOLVER_RUNS
# ============================================================================
class SolverRun(Base):
    __tablename__ = "solver_runs"
    
    solver_run_id = Column(Integer, primary_key=True)
    academic_year = Column(Integer, nullable=False)
    semester = Column(Integer, nullable=False)
    solver_type = Column(String(50), nullable=False)
    run_timestamp = Column(DateTime, default=func.now(), nullable=False)
    solver_time_seconds = Column(Numeric(10, 2))
    total_violations = Column(Integer, default=0)
    total_penalty_points = Column(Integer, default=0)
    status = Column(Enum('pending', 'running', 'completed', 'failed'), default='pending')
    error_message = Column(Text)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relationships
    generated_schedules = relationship("GeneratedSchedule", back_populates="solver_run")
    
    __table_args__ = (
        Index('idx_academic_year_semester', 'academic_year', 'semester'),
        Index('idx_status', 'status'),
        Index('idx_run_timestamp', 'run_timestamp'),
    )


# ============================================================================
# UNMATCHED SOLVER ENTRIES
# ============================================================================
class UnmatchedSolverEntry(Base):
    __tablename__ = "unmatched_solver_entries"

    entry_id = Column(Integer, primary_key=True)
    solver_run_id = Column(Integer, ForeignKey("solver_runs.solver_run_id", ondelete="CASCADE"), nullable=False)
    raw_entry = Column(Text, nullable=False)
    mapped_course_code = Column(String(50))
    mapped_room_code = Column(String(50))
    offering_found = Column(Boolean, default=False)
    room_found = Column(Boolean, default=False)
    created_at = Column(DateTime, default=func.now())

    # Relationships
    solver_run = relationship("SolverRun")

    __table_args__ = (
        Index('idx_solver_run', 'solver_run_id'),
        Index('idx_created_at', 'created_at'),
    )


# ============================================================================
# 15. MANUAL_SCHEDULE_UPLOADS
# ============================================================================
class ManualScheduleUpload(Base):
    __tablename__ = "manual_schedule_uploads"
    
    upload_id = Column(Integer, primary_key=True)
    filename = Column(String(255), nullable=False)
    uploaded_by = Column(String(100))
    upload_timestamp = Column(DateTime, default=func.now(), nullable=False)
    academic_year = Column(Integer, nullable=False)
    semester = Column(Integer, nullable=False)
    total_entries = Column(Integer, default=0)
    total_violations = Column(Integer, default=0)
    total_penalty_points = Column(Integer, default=0)
    validation_status = Column(Enum('pending', 'validated', 'invalid'), default='pending')
    error_summary = Column(Text)
    created_at = Column(DateTime, default=func.now())
    
    # Relationships
    generated_schedules = relationship("GeneratedSchedule", back_populates="manual_upload")
    
    __table_args__ = (
        Index('idx_academic_year_semester', 'academic_year', 'semester'),
        Index('idx_validation_status', 'validation_status'),
        Index('idx_upload_timestamp', 'upload_timestamp'),
    )


# ============================================================================
# 16. GENERATED_SCHEDULES
# ============================================================================
class GeneratedSchedule(Base):
    __tablename__ = "generated_schedules"
    
    schedule_id = Column(Integer, primary_key=True)
    offering_id = Column(Integer, ForeignKey("course_offerings.offering_id", ondelete="CASCADE"), nullable=False)
    room_id = Column(Integer, ForeignKey("rooms.room_id", ondelete="RESTRICT"), nullable=False)
    day_of_week = Column(Enum('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'), nullable=False)
    start_time = Column(Time, nullable=False)
    end_time = Column(Time, nullable=False)
    timeslot_id = Column(Integer, ForeignKey("timeslots.timeslot_id", ondelete="SET NULL"))
    meeting_type = Column(Enum('lecture', 'lab', 'seminar', 'tutorial'), nullable=False)
    meeting_pattern = Column(String(10))
    meeting_instance = Column(Integer, default=1, nullable=False)
    schedule_source = Column(Enum('automated', 'manual'), nullable=False)
    soft_violation_count = Column(Integer, default=0)
    solver_run_id = Column(Integer, ForeignKey("solver_runs.solver_run_id", ondelete="SET NULL"))
    upload_id = Column(Integer, ForeignKey("manual_schedule_uploads.upload_id", ondelete="SET NULL"))
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    
    # Relationships
    offering = relationship("CourseOffering", back_populates="generated_schedules")
    room = relationship("Room", back_populates="generated_schedules")
    timeslot = relationship("Timeslot", back_populates="generated_schedules")
    solver_run = relationship("SolverRun", back_populates="generated_schedules")
    manual_upload = relationship("ManualScheduleUpload", back_populates="generated_schedules")
    schedule_violations = relationship("ScheduleViolation", back_populates="schedule", cascade="all, delete-orphan")
    
    __table_args__ = (
        Index('idx_offering', 'offering_id'),
        Index('idx_room', 'room_id'),
        Index('idx_day_time', 'day_of_week', 'start_time'),
        Index('idx_source', 'schedule_source'),
        Index('idx_solver_run', 'solver_run_id'),
        Index('idx_upload', 'upload_id'),
    )


# ============================================================================
# 17. SCHEDULE_VIOLATIONS
# ============================================================================
class ScheduleViolation(Base):
    __tablename__ = "schedule_violations"
    
    violation_id = Column(Integer, primary_key=True)
    schedule_id = Column(Integer, ForeignKey("generated_schedules.schedule_id", ondelete="CASCADE"), nullable=False)
    rule_id = Column(Integer, ForeignKey("violation_rules.rule_id", ondelete="RESTRICT"), nullable=False)
    violation_details = Column(Text)
    detected_at = Column(DateTime, default=func.now(), nullable=False)
    created_at = Column(DateTime, default=func.now())
    
    # Relationships
    schedule = relationship("GeneratedSchedule", back_populates="schedule_violations")
    rule = relationship("ViolationRule", back_populates="schedule_violations")
    
    __table_args__ = (
        Index('idx_schedule', 'schedule_id'),
        Index('idx_rule', 'rule_id'),
        Index('idx_detected_at', 'detected_at'),
    )

# Schema is applied explicitly via `manage_db.py` to avoid import-time DB connections.
