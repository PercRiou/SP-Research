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

        # 1a. Ensure each department has at least one large lecture hall (and a decent lab)
        # so offerings always have a compatible room.
        print("Ensuring large rooms per department...")
        custodians = db.query(models.Custodian).all()
        default_custodian_id = random.choice(custodians).custodian_id if custodians else None

        for dept in dept_objs:
            lecture_code = f"LH_{dept.department_id}"
            lab_code = f"LAB_{dept.department_id}"

            lecture_room = db.query(models.Room).filter_by(room_code=lecture_code).first()
            if not lecture_room:
                lecture_room = models.Room(
                    room_code=lecture_code,
                    room_name=f"Lecture Hall ({dept.department_id})",
                    capacity=200,
                    is_lab=False,
                    custodian_id=default_custodian_id,
                )
                db.add(lecture_room)
                db.commit()
                db.refresh(lecture_room)

            lab_room = db.query(models.Room).filter_by(room_code=lab_code).first()
            if not lab_room:
                lab_room = models.Room(
                    room_code=lab_code,
                    room_name=f"Computer Lab ({dept.department_id})",
                    capacity=60,
                    is_lab=True,
                    custodian_id=default_custodian_id,
                )
                db.add(lab_room)
                db.commit()
                db.refresh(lab_room)

            # Ensure the room_department link exists so dept-based routing/preference checks succeed.
            if not db.query(models.RoomDepartment).filter_by(room_id=lecture_room.room_id, department_id=dept.department_id).first():
                db.add(models.RoomDepartment(room_id=lecture_room.room_id, department_id=dept.department_id, is_primary=True))
            if not db.query(models.RoomDepartment).filter_by(room_id=lab_room.room_id, department_id=dept.department_id).first():
                db.add(models.RoomDepartment(room_id=lab_room.room_id, department_id=dept.department_id, is_primary=True))
        db.commit()

        # 1a. Timeslots (ensure early so other seeds can reference them)
        print("Ensuring timeslots...")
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
            existing_ts = (
                db.query(models.Timeslot)
                .filter(
                    models.Timeslot.day_of_week == day,
                    models.Timeslot.start_time == start,
                    models.Timeslot.end_time == end,
                )
                .first()
            )
            if not existing_ts:
                db.add(
                    models.Timeslot(
                        day_of_week=day,
                        start_time=start,
                        end_time=end,
                        duration_hours=duration,
                        is_blocked=False,
                    )
                )
        db.commit()

        # 1b. Custodians (ensure at least 5)
        print("Ensuring custodians...")
        existing_custodians = db.query(models.Custodian).count()
        if existing_custodians < 5:
            for i in range(existing_custodians + 1, 6):
                emp_id = f"CUST{i:03d}"
                if not db.query(models.Custodian).filter_by(employee_id=emp_id).first():
                    dept = random.choice(dept_objs)
                    # Vary work hours slightly to exercise custodian-availability penalty (SC3)
                    start_hour = random.choice([7, 8, 9])
                    end_hour = start_hour + 8
                    cust = models.Custodian(
                        employee_id=emp_id,
                        first_name="Custodian",
                        last_name=str(i),
                        email=f"custodian{i}@example.edu",
                        department_id=dept.department_id,
                        work_start_time=time(start_hour, 0),
                        work_end_time=time(end_hour, 0),
                        max_daily_hours=8.0,
                    )
                    db.add(cust)
            db.commit()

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

        # 2b. Professor timeslot constraints
        # - Most professors: 3 preferred + 1 forbidden
        # - A few professors: 2-3 fixed timeslots (hard availability)
        print("Ensuring professor timeslot constraints...")
        all_timeslots = db.query(models.Timeslot).filter(models.Timeslot.is_blocked == False).all()  # noqa: E712
        professors = db.query(models.Professor).all()
        if all_timeslots and professors:
            fixed_prof_ids = {p.professor_id for p in random.sample(professors, k=max(1, len(professors) // 10))}
            for prof in professors:
                existing_rows = (
                    db.query(models.ProfessorTimeslot)
                    .filter(models.ProfessorTimeslot.professor_id == prof.professor_id)
                    .count()
                )
                if existing_rows > 0:
                    continue

                if prof.professor_id in fixed_prof_ids:
                    fixed_slots = random.sample(all_timeslots, k=min(3, len(all_timeslots)))
                    for ts in fixed_slots:
                        db.add(
                            models.ProfessorTimeslot(
                                professor_id=prof.professor_id,
                                timeslot_id=ts.timeslot_id,
                                constraint_type="fixed",
                                notes="seed: fixed availability",
                            )
                        )
                else:
                    preferred_slots = random.sample(all_timeslots, k=min(3, len(all_timeslots)))
                    forbidden_slot = random.choice([t for t in all_timeslots if t.timeslot_id not in {s.timeslot_id for s in preferred_slots}]) if len(all_timeslots) > 3 else None

                    for ts in preferred_slots:
                        db.add(
                            models.ProfessorTimeslot(
                                professor_id=prof.professor_id,
                                timeslot_id=ts.timeslot_id,
                                constraint_type="preferred",
                                notes="seed: preferred",
                            )
                        )
                    if forbidden_slot:
                        db.add(
                            models.ProfessorTimeslot(
                                professor_id=prof.professor_id,
                                timeslot_id=forbidden_slot.timeslot_id,
                                constraint_type="forbidden",
                                notes="seed: forbidden",
                            )
                        )
            db.commit()

        # 3. Rooms (ensure at least 12 with varied capacities)
        print("Ensuring rooms...")
        custodians = db.query(models.Custodian).all()
        target_rooms = 12
        existing_rooms = db.query(models.Room).count()
        for i in range(existing_rooms + 1, target_rooms + 1):
            room_code = f"RM{i:03d}"
            if db.query(models.Room).filter_by(room_code=room_code).first():
                continue
            # Wider range for better capacity testing.
            is_lab = random.choice([True, False])
            if is_lab:
                capacity = random.choice([20, 25, 30, 35, 40])
            else:
                capacity = random.choice([30, 40, 50, 60, 75, 100, 120])
            room = models.Room(
                room_code=room_code,
                room_name=f"Room {i}",
                capacity=capacity,
                is_lab=is_lab,
                custodian_id=random.choice(custodians).custodian_id if custodians else None,
            )
            db.add(room)
        db.commit()

        # Ensure room_department links for routing / preference constraints
        rooms = db.query(models.Room).all()
        for room in rooms:
            # Give each room 1 primary dept and sometimes a secondary.
            primary = random.choice(dept_objs)
            if not db.query(models.RoomDepartment).filter_by(room_id=room.room_id, department_id=primary.department_id).first():
                db.add(models.RoomDepartment(room_id=room.room_id, department_id=primary.department_id, is_primary=True))
            if random.random() < 0.25:
                secondary = random.choice([d for d in dept_objs if d.department_id != primary.department_id])
                if not db.query(models.RoomDepartment).filter_by(room_id=room.room_id, department_id=secondary.department_id).first():
                    db.add(models.RoomDepartment(room_id=room.room_id, department_id=secondary.department_id, is_primary=False))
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

        # 4b. Course timeslot restrictions (allowed/required)
        print("Ensuring course timeslot restrictions...")
        all_timeslots = db.query(models.Timeslot).filter(models.Timeslot.is_blocked == False).all()  # noqa: E712
        if all_timeslots:
            # Simple partitions: morning vs afternoon (based on start_time)
            morning = [t for t in all_timeslots if t.start_time < time(12, 30)]
            afternoon = [t for t in all_timeslots if t.start_time >= time(12, 30)]

            for course in course_objs:
                # Only seed if the course has no course_timeslots yet
                existing_ct = (
                    db.query(models.CourseTimeslot)
                    .filter(models.CourseTimeslot.course_id == course.course_id)
                    .count()
                )
                if existing_ct > 0:
                    continue

                # Lecture meeting type: allow a small subset; mark 1-2 required.
                lecture_pool = morning if morning else all_timeslots
                lecture_allowed = random.sample(lecture_pool, k=min(6, len(lecture_pool)))
                lecture_required = set(random.sample(lecture_allowed, k=min(2, len(lecture_allowed))))
                for ts in lecture_allowed:
                    db.add(
                        models.CourseTimeslot(
                            course_id=course.course_id,
                            timeslot_id=ts.timeslot_id,
                            meeting_type="lecture",
                            is_required=ts in lecture_required,
                        )
                    )

                # Lab meeting type: only for courses with lab hours; prefer afternoon.
                if bool(getattr(course, "is_lab", False)) or int(getattr(course, "lab_hours", 0) or 0) > 0:
                    lab_pool = afternoon if afternoon else all_timeslots
                    lab_allowed = random.sample(lab_pool, k=min(4, len(lab_pool)))
                    lab_required = set(random.sample(lab_allowed, k=1)) if lab_allowed else set()
                    for ts in lab_allowed:
                        db.add(
                            models.CourseTimeslot(
                                course_id=course.course_id,
                                timeslot_id=ts.timeslot_id,
                                meeting_type="lab",
                                is_required=ts in lab_required,
                            )
                        )
            db.commit()

        # 5. Curriculum Versions
        print("Creating curriculum versions...")
        for dept in dept_objs:
            for year in (2024, 2025):
                if not db.query(models.CurriculumVersion).filter_by(department_id=dept.department_id, version_year=year).first():
                    cv = models.CurriculumVersion(
                        department_id=dept.department_id,
                        version_year=year,
                        active_from=date(year, 1, 1),
                        description=f"{year} Curriculum for {dept.department_id}"
                    )
                    db.add(cv)
        db.commit()

        # 6. Course Offerings
        print("Creating course offerings...")
        profs = db.query(models.Professor).all()
        rooms = db.query(models.Room).all()
        max_any_capacity = max((int(r.capacity or 0) for r in rooms), default=50)
        max_lab_capacity = max((int(r.capacity or 0) for r in rooms if bool(r.is_lab)), default=30)

        # Create offerings across multiple terms for broader testing.
        terms = [(2024, 1), (2024, 2), (2025, 1), (2025, 2)]

        for course in course_objs:
            # Create 1-3 sections per course per selected term subset
            for academic_year, semester in random.sample(terms, k=2):
                section_total = random.randint(1, 3)
                for section_num in range(1, section_total + 1):
                    section_id = f"{course.course_code[:6]}{section_num}"  # <= 10 chars

                    course_dept = db.query(models.CourseDepartment).filter_by(course_id=course.course_id, is_primary=True).first()
                    if not course_dept:
                        continue

                    cv = (
                        db.query(models.CurriculumVersion)
                        .filter_by(department_id=course_dept.department_id, version_year=academic_year)
                        .first()
                    )
                    if not cv:
                        continue

                    existing = (
                        db.query(models.CourseOffering)
                        .filter_by(
                            course_id=course.course_id,
                            academic_year=academic_year,
                            semester=semester,
                            section_id=section_id,
                        )
                        .first()
                    )
                    # Determine a safe per-offering capacity bound.
                    is_lab_course = bool(getattr(course, "is_lab", False)) or int(getattr(course, "lab_hours", 0) or 0) > 0
                    capacity_limit = max_lab_capacity if is_lab_course else max_any_capacity
                    capacity_limit = max(1, int(capacity_limit or 1))

                    dept_profs = [p for p in profs if p.department_id == course_dept.department_id]
                    if not dept_profs:
                        print(f"Skipping offering for {course.course_code} - no professors found in {course_dept.department_id}")
                        continue

                    # Generate expected students.
                    # Some offerings are intentionally oversized (expected > capacity_limit) to exercise
                    # the system's auto-splitting into multiple sections during scheduling.
                    # Keep oversize bounded to avoid exploding section counts.
                    base_low = max(5, int(capacity_limit * 0.4))
                    base_high = max(10, int(capacity_limit * 1.1))
                    expected = random.randint(base_low, base_high)

                    # ~15% of offerings become oversize, up to 3x the per-room capacity.
                    if random.random() < 0.15:
                        oversize_high = max(base_high + 1, int(capacity_limit * 3))
                        expected = random.randint(max(base_high + 1, capacity_limit + 1), oversize_high)

                    if existing:
                        # If an offering already exists (e.g., reseeding), do not overwrite it.
                        # Oversize offerings are allowed; the scheduler will split them into sections.
                        continue

                    prof = random.choice(dept_profs)
                    offering = models.CourseOffering(
                        course_id=course.course_id,
                        professor_id=prof.professor_id,
                        is_professor_locked=False,
                        curriculum_version_id=cv.curriculum_version_id,
                        academic_year=academic_year,
                        semester=semester,
                        section_id=section_id,
                        expected_student_count=expected,
                    )
                    db.add(offering)
        db.commit()
        
        print("Large dataset seeded successfully!")

    except Exception as e:
        print(f"Error seeding data: {e}")
        db.rollback()
    finally:
        db.close()

if __name__ == "__main__":
    seed_large_data()
