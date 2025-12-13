import sys
import random
from datetime import time, date
from app.database import SessionLocal, engine
from app import models

# Create tables if they don't exist
models.Base.metadata.create_all(bind=engine)

def seed_large_data():
    db = SessionLocal()
    try:
        print("Seeding large dataset...")

        # 1. Departments
        depts = ["CS", "MATH", "PHY", "ENG", "BIO"]
        dept_objs = []
        for code in depts:
            dept = db.query(models.Department).filter_by(department_id=code).first()
            if not dept:
                dept = models.Department(
                    department_id=code,
                    department_code=code,
                    department_name=f"Department of {code}",
                    description=f"Description for {code}"
                )
                db.add(dept)
                db.commit()
                db.refresh(dept)
            dept_objs.append(dept)
        
        print(f"Ensured {len(dept_objs)} departments.")

        # 2. Professors (20)
        print("Creating 20 professors...")
        for i in range(1, 21):
            emp_id = f"PROF{i:03d}"
            if not db.query(models.Professor).filter_by(employee_id=emp_id).first():
                dept = random.choice(dept_objs)
                prof = models.Professor(
                    employee_id=emp_id,
                    first_name=f"Professor",
                    last_name=f"{i}",
                    department_id=dept.department_id,
                    max_teaching_units=15,
                    min_teaching_units=3
                )
                db.add(prof)
        db.commit()

        # 3. Rooms (10)
        print("Creating 10 rooms...")
        for i in range(1, 11):
            room_code = f"RM{i:03d}"
            if not db.query(models.Room).filter_by(room_code=room_code).first():
                room = models.Room(
                    room_code=room_code,
                    room_name=f"Room {i}",
                    capacity=random.choice([30, 40, 50]),
                    is_lab=random.choice([True, False])
                )
                db.add(room)
        db.commit()

        # 4. Courses (30)
        print("Creating 30 courses...")
        course_objs = []
        for i in range(1, 31):
            course_code = f"CS{i:03d}"
            course = db.query(models.Course).filter_by(course_code=course_code).first()
            if not course:
                is_lab = random.choice([True, False])
                course = models.Course(
                    course_code=course_code,
                    course_name=f"Course {i}",
                    year_level=random.randint(1, 4),
                    is_lab=is_lab,
                    units=3,
                    lecture_hours=2 if is_lab else 3,
                    lab_hours=3 if is_lab else 0
                )
                db.add(course)
                db.commit()
                db.refresh(course)
                
                # Link to department
                dept = random.choice(dept_objs)
                cd = models.CourseDepartment(
                    course_id=course.course_id,
                    department_id=dept.department_id,
                    is_primary=True
                )
                db.add(cd)
                db.commit()
            course_objs.append(course)

        # 5. Curriculum Versions
        print("Creating curriculum versions...")
        for dept in dept_objs:
            if not db.query(models.CurriculumVersion).filter_by(department_id=dept.department_id, version_year=2025).first():
                cv = models.CurriculumVersion(
                    department_id=dept.department_id,
                    version_year=2025,
                    active_from=date(2025, 1, 1),
                    description=f"2025 Curriculum for {dept.department_id}"
                )
                db.add(cv)
        db.commit()

        # 6. Course Offerings
        print("Creating course offerings...")
        profs = db.query(models.Professor).all()
        
        for course in course_objs:
            # Create 1-2 sections per course
            for section_num in range(1, random.randint(2, 3)):
                section_id = f"{course.course_code}-{section_num}"
                
                # Find department for this course
                course_dept = db.query(models.CourseDepartment).filter_by(course_id=course.course_id, is_primary=True).first()
                if course_dept:
                    cv = db.query(models.CurriculumVersion).filter_by(department_id=course_dept.department_id).first()
                    if cv:
                        if not db.query(models.CourseOffering).filter_by(section_id=section_id).first():
                            # Filter professors by department
                            dept_profs = [p for p in profs if p.department_id == course_dept.department_id]
                            
                            if dept_profs:
                                prof = random.choice(dept_profs)
                                offering = models.CourseOffering(
                                    course_id=course.course_id,
                                    professor_id=prof.professor_id,
                                    is_professor_locked=False,
                                    curriculum_version_id=cv.curriculum_version_id,
                                    academic_year=2025,
                                    semester=1,
                                    section_id=section_id,
                                    expected_student_count=random.randint(20, 40)
                                )
                                db.add(offering)
                            else:
                                print(f"Skipping offering for {course.course_code} - no professors found in {course_dept.department_id}")
        db.commit()
        
        # 7. Timeslots (if not exist)
        print("Ensuring timeslots...")
        if db.query(models.Timeslot).count() == 0:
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
                ts = models.Timeslot(
                    day_of_week=day,
                    start_time=start,
                    end_time=end,
                    duration_hours=duration,
                    is_blocked=False
                )
                db.add(ts)
             db.commit()

        print("Large dataset seeded successfully!")

    except Exception as e:
        print(f"Error seeding data: {e}")
        db.rollback()
    finally:
        db.close()

if __name__ == "__main__":
    seed_large_data()
