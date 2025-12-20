"""
Database seed script for pre-populated master data
Usage: python seed_database.py
"""
import sys
from datetime import date, time, datetime, timedelta
from app.database import SessionLocal
from app import models


def _upsert(db, model_cls, *, lookup: dict, values: dict):
    instance = db.query(model_cls).filter_by(**lookup).one_or_none()
    if instance is None:
        instance = model_cls(**{**lookup, **values})
        db.add(instance)
        db.flush()
        return instance, True

    for key, value in values.items():
        setattr(instance, key, value)
    db.flush()
    return instance, False

def seed_database():
    """Populate database with example data"""
    db = SessionLocal()
    
    try:
        # ============================================================================
        # DEPARTMENTS
        # ============================================================================
        print("Creating departments...")
        dept_cs, _ = _upsert(
            db,
            models.Department,
            lookup={"department_id": "CS"},
            values={
                "department_code": "CS",
                "department_name": "Computer Science",
                "description": "Department of Computer Science and Engineering",
            },
        )
        dept_math, _ = _upsert(
            db,
            models.Department,
            lookup={"department_id": "MATH"},
            values={
                "department_code": "MATH",
                "department_name": "Mathematics",
                "description": "Department of Mathematics",
            },
        )
        dept_physics, _ = _upsert(
            db,
            models.Department,
            lookup={"department_id": "PHY"},
            values={
                "department_code": "PHY",
                "department_name": "Physics",
                "description": "Department of Physics",
            },
        )
        db.commit()
        
        # ============================================================================
        # TIMESLOTS
        # ============================================================================
        print("Creating timeslots...")
        timeslots_data = [
            ("Monday", time(9, 0), time(10, 30), 1.5),
            ("Monday", time(10, 45), time(12, 15), 1.5),
            ("Monday", time(13, 0), time(14, 30), 1.5),
            ("Monday", time(14, 45), time(16, 15), 1.5),
            ("Tuesday", time(9, 0), time(10, 30), 1.5),
            ("Tuesday", time(10, 45), time(12, 15), 1.5),
            ("Tuesday", time(13, 0), time(14, 30), 1.5),
            ("Tuesday", time(14, 45), time(16, 15), 1.5),
            ("Wednesday", time(9, 0), time(10, 30), 1.5),
            ("Wednesday", time(10, 45), time(12, 15), 1.5),
            ("Wednesday", time(13, 0), time(14, 30), 1.5),
            ("Wednesday", time(14, 45), time(16, 15), 1.5),
            ("Thursday", time(9, 0), time(10, 30), 1.5),
            ("Thursday", time(10, 45), time(12, 15), 1.5),
            ("Thursday", time(13, 0), time(14, 30), 1.5),
            ("Thursday", time(14, 45), time(16, 15), 1.5),
            ("Friday", time(9, 0), time(10, 30), 1.5),
            ("Friday", time(10, 45), time(12, 15), 1.5),
            ("Friday", time(13, 0), time(14, 30), 1.5),
            ("Friday", time(14, 45), time(16, 15), 1.5),
        ]
        
        for day, start, end, duration in timeslots_data:
            _upsert(
                db,
                models.Timeslot,
                lookup={"day_of_week": day, "start_time": start, "end_time": end},
                values={"duration_hours": duration, "is_blocked": False},
            )
        db.commit()
        
        # ============================================================================
        # CUSTODIANS
        # ============================================================================
        print("Creating custodians...")
        custodian1, _ = _upsert(
            db,
            models.Custodian,
            lookup={"employee_id": "CST001"},
            values={
                "first_name": "John",
                "last_name": "Smith",
                "email": "john.smith@university.edu",
                "department_id": dept_cs.department_id,
                "work_start_time": time(7, 0),
                "work_end_time": time(15, 0),
                "max_daily_hours": 8.0,
            },
        )
        custodian2, _ = _upsert(
            db,
            models.Custodian,
            lookup={"employee_id": "CST002"},
            values={
                "first_name": "Maria",
                "last_name": "Garcia",
                "email": "maria.garcia@university.edu",
                "department_id": dept_cs.department_id,
                "work_start_time": time(8, 0),
                "work_end_time": time(16, 0),
                "max_daily_hours": 8.0,
            },
        )
        db.commit()
        
        # ============================================================================
        # ROOMS
        # ============================================================================
        print("Creating rooms...")
        room_a101, _ = _upsert(
            db,
            models.Room,
            lookup={"room_code": "A101"},
            values={
                "room_name": "Lecture Hall A101",
                "capacity": 100,
                "is_lab": False,
                "custodian_id": custodian1.custodian_id,
            },
        )
        room_a102, _ = _upsert(
            db,
            models.Room,
            lookup={"room_code": "A102"},
            values={
                "room_name": "Lecture Hall A102",
                "capacity": 75,
                "is_lab": False,
                "custodian_id": custodian1.custodian_id,
            },
        )
        room_lab01, _ = _upsert(
            db,
            models.Room,
            lookup={"room_code": "LAB01"},
            values={
                "room_name": "Computer Lab 1",
                "capacity": 30,
                "is_lab": True,
                "custodian_id": custodian2.custodian_id,
            },
        )
        room_lab02, _ = _upsert(
            db,
            models.Room,
            lookup={"room_code": "LAB02"},
            values={
                "room_name": "Computer Lab 2",
                "capacity": 30,
                "is_lab": True,
                "custodian_id": custodian2.custodian_id,
            },
        )
        db.commit()
        
        # Assign rooms to departments
        _upsert(
            db,
            models.RoomDepartment,
            lookup={"room_id": room_a101.room_id, "department_id": dept_cs.department_id},
            values={"is_primary": True},
        )
        _upsert(
            db,
            models.RoomDepartment,
            lookup={"room_id": room_a102.room_id, "department_id": dept_math.department_id},
            values={"is_primary": True},
        )
        _upsert(
            db,
            models.RoomDepartment,
            lookup={"room_id": room_lab01.room_id, "department_id": dept_cs.department_id},
            values={"is_primary": True},
        )
        _upsert(
            db,
            models.RoomDepartment,
            lookup={"room_id": room_lab02.room_id, "department_id": dept_cs.department_id},
            values={"is_primary": False},
        )
        db.commit()
        
        # ============================================================================
        # PROFESSORS
        # ============================================================================
        print("Creating professors...")
        prof1, _ = _upsert(
            db,
            models.Professor,
            lookup={"employee_id": "PROF001"},
            values={
                "first_name": "Dr. Alice",
                "last_name": "Johnson",
                "department_id": dept_cs.department_id,
                "max_teaching_units": 15,
                "min_teaching_units": 8,
                "max_consecutive_classes": 3,
            },
        )
        prof2, _ = _upsert(
            db,
            models.Professor,
            lookup={"employee_id": "PROF002"},
            values={
                "first_name": "Dr. Bob",
                "last_name": "Wilson",
                "department_id": dept_cs.department_id,
                "max_teaching_units": 12,
                "min_teaching_units": 6,
                "max_consecutive_classes": 3,
            },
        )
        prof3, _ = _upsert(
            db,
            models.Professor,
            lookup={"employee_id": "PROF003"},
            values={
                "first_name": "Dr. Carol",
                "last_name": "Davis",
                "department_id": dept_math.department_id,
                "max_teaching_units": 15,
                "min_teaching_units": 8,
                "max_consecutive_classes": 2,
            },
        )
        db.commit()
        
        # ============================================================================
        # PROFESSOR_TIMESLOTS
        # ============================================================================
        print("Setting professor timeslot constraints...")
        # Prof1 prefers Monday/Wednesday mornings
        # Prof2 prefers Tuesday/Thursday
        # Prof3 has forbidden slots
        
        # You can add constraints here after fetching timeslots
        
        # ============================================================================
        # CURRICULUM_VERSIONS
        # ============================================================================
        print("Creating curriculum versions...")
        curr_cs_2024, _ = _upsert(
            db,
            models.CurriculumVersion,
            lookup={
                "department_id": dept_cs.department_id,
                "version_year": 2024,
                "active_from": date(2024, 9, 1),
            },
            values={
                "applicable_years": "1,2,3,4",
                "active_until": date(2025, 8, 31),
                "description": "Computer Science Program 2024-2025",
            },
        )
        curr_math_2024, _ = _upsert(
            db,
            models.CurriculumVersion,
            lookup={
                "department_id": dept_math.department_id,
                "version_year": 2024,
                "active_from": date(2024, 9, 1),
            },
            values={
                "applicable_years": "1,2,3,4",
                "active_until": date(2025, 8, 31),
                "description": "Mathematics Program 2024-2025",
            },
        )
        db.commit()
        
        # ============================================================================
        # COURSES
        # ============================================================================
        print("Creating courses...")
        course_cs101, _ = _upsert(
            db,
            models.Course,
            lookup={"course_code": "CS101"},
            values={
                "course_name": "Introduction to Computer Science",
                "year_level": 1,
                "is_lab": False,
                "units": 3,
                "lecture_hours": 45,
                "lab_hours": 0,
                "description": "Fundamentals of programming and computer science",
            },
        )
        course_cs102, _ = _upsert(
            db,
            models.Course,
            lookup={"course_code": "CS102"},
            values={
                "course_name": "Programming Lab I",
                "year_level": 1,
                "is_lab": True,
                "units": 2,
                "lecture_hours": 0,
                "lab_hours": 30,
                "description": "Programming hands-on lab",
            },
        )
        course_math101, _ = _upsert(
            db,
            models.Course,
            lookup={"course_code": "MATH101"},
            values={
                "course_name": "Calculus I",
                "year_level": 1,
                "is_lab": False,
                "units": 4,
                "lecture_hours": 60,
                "lab_hours": 0,
                "description": "Differential calculus",
            },
        )
        db.commit()
        
        # Assign courses to departments
        _upsert(
            db,
            models.CourseDepartment,
            lookup={"course_id": course_cs101.course_id, "department_id": dept_cs.department_id},
            values={"is_primary": True},
        )
        _upsert(
            db,
            models.CourseDepartment,
            lookup={"course_id": course_cs102.course_id, "department_id": dept_cs.department_id},
            values={"is_primary": True},
        )
        _upsert(
            db,
            models.CourseDepartment,
            lookup={"course_id": course_math101.course_id, "department_id": dept_math.department_id},
            values={"is_primary": True},
        )
        db.commit()
        
        # ============================================================================
        # COURSE_TIMESLOTS
        # ============================================================================
        print("Setting course timeslot requirements...")
        # CS101 lectures on MWF 9:00-10:30
        # CS102 labs on W 2:00-3:30
        # MATH101 lectures on TR 9:00-10:30
        
        # ============================================================================
        # COURSE_OFFERINGS
        # ============================================================================
        print("Creating course offerings...")
        _upsert(
            db,
            models.CourseOffering,
            lookup={
                "course_id": course_cs101.course_id,
                "academic_year": 2024,
                "semester": 1,
                "section_id": "A",
            },
            values={
                "professor_id": prof1.professor_id,
                "curriculum_version_id": curr_cs_2024.curriculum_version_id,
                "expected_student_count": 45,
                "notes": "Morning section",
            },
        )
        _upsert(
            db,
            models.CourseOffering,
            lookup={
                "course_id": course_cs102.course_id,
                "academic_year": 2024,
                "semester": 1,
                "section_id": "A",
            },
            values={
                "professor_id": prof2.professor_id,
                "curriculum_version_id": curr_cs_2024.curriculum_version_id,
                "expected_student_count": 25,
                "notes": "Lab section",
            },
        )
        _upsert(
            db,
            models.CourseOffering,
            lookup={
                "course_id": course_math101.course_id,
                "academic_year": 2024,
                "semester": 1,
                "section_id": "A",
            },
            values={
                "professor_id": prof3.professor_id,
                "curriculum_version_id": curr_math_2024.curriculum_version_id,
                "expected_student_count": 50,
                "notes": "Main section",
            },
        )
        db.commit()
        
        # ============================================================================
        # VIOLATION_RULES
        # ============================================================================
        print("Creating violation rules...")
        rules = [
            {
                "rule_code": "HR001",
                "rule_name": "Room Capacity Exceeded",
                "constraint_type": "hard",
                "penalty_points": 100,
                "description": "Course section exceeds room capacity",
            },
            {
                "rule_code": "HR002",
                "rule_name": "Professor Double-Booked",
                "constraint_type": "hard",
                "penalty_points": 100,
                "description": "Professor has overlapping classes",
            },
            {
                "rule_code": "HR003",
                "rule_name": "Room Double-Booked",
                "constraint_type": "hard",
                "penalty_points": 100,
                "description": "Room has overlapping sessions",
            },
            {
                "rule_code": "SR001",
                "rule_name": "Professor Preference Violation",
                "constraint_type": "soft",
                "penalty_points": 10,
                "description": "Professor scheduled outside preferred timeslot",
            },
            {
                "rule_code": "SR002",
                "rule_name": "Room Preference Violation",
                "constraint_type": "soft",
                "penalty_points": 5,
                "description": "Room not primary for department",
            },
            {
                "rule_code": "HR004",
                "rule_name": "Professor Forbidden Timeslot",
                "constraint_type": "hard",
                "penalty_points": 50,
                "description": "Professor scheduled on a forbidden timeslot",
            },
            {
                "rule_code": "HR005",
                "rule_name": "Course Timeslot Restriction",
                "constraint_type": "hard",
                "penalty_points": 50,
                "description": "Course scheduled outside allowed/required timeslot",
            },
        ]

        for rule in rules:
            lookup = {"rule_code": rule["rule_code"]}
            values = {k: v for k, v in rule.items() if k != "rule_code"}
            _upsert(db, models.ViolationRule, lookup=lookup, values=values)

        db.commit()
        
        print("✓ Database seeded successfully!")
        print(f"  - {3} Departments")
        print(f"  - {20} Timeslots")
        print(f"  - {2} Custodians")
        print(f"  - {4} Rooms")
        print(f"  - {3} Professors")
        print(f"  - {2} Curriculum Versions")
        print(f"  - {3} Courses")
        print(f"  - {3} Course Offerings")
        print(f"  - {7} Violation Rules")
        
    except Exception as e:
        print(f"✗ Error seeding database: {e}")
        db.rollback()
        sys.exit(1)
    finally:
        db.close()

if __name__ == "__main__":
    seed_database()
