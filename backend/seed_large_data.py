import sys
import random
from datetime import time, date
from app.database import SessionLocal, engine
from app import models

# Create tables if they don't exist
models.Base.metadata.create_all(bind=engine)

def seed_large_data():
    db = SessionLocal()
    # Define target term for subsequent normalization passes
    target_academic_year = 2025
    target_semester = 1
    try:
        print("Seeding large dataset...")

        # ------------------------------------------------------------------
        # Normalize existing data for schedulability (idempotent)
        # ------------------------------------------------------------------
        # The scheduler treats "required" course timeslots and professor "fixed/forbidden"
        # timeslots as hard constraints. Randomly seeding these can easily create an
        # unschedulable dataset (both LP and ASP). To keep the synthetic dataset reliably
        # schedulable, we relax these hard constraints on every seed run.
        try:
            removed = (
                db.query(models.ProfessorTimeslot)
                .filter(models.ProfessorTimeslot.constraint_type.in_(["fixed", "forbidden"]))
                .delete(synchronize_session=False)
            )
            if removed:
                print(f"Removed {removed} hard professor timeslot constraints (fixed/forbidden).")

            # Be aggressive: ensure no CourseTimeslot row is marked required.
            updated = db.query(models.CourseTimeslot).update(
                {models.CourseTimeslot.is_required: False}, synchronize_session=False
            )
            if updated:
                print(f"Relaxed {updated} course timeslots (set is_required=false).")

            # Keep unit constraints from making auto-splitting infeasible.
            prof_updated = (
                db.query(models.Professor)
                .filter(models.Professor.max_teaching_units < 27)
                .update({models.Professor.max_teaching_units: 27}, synchronize_session=False)
            )
            if prof_updated:
                print(f"Raised max_teaching_units to 27 for {prof_updated} professors.")
            db.commit()
        except Exception:
            db.rollback()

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
            else:
                # If reseeding on top of an older dataset, normalize capacities.
                if int(lecture_room.capacity or 0) < 200:
                    lecture_room.capacity = 200
                    db.add(lecture_room)
                    db.commit()

            lab_room = db.query(models.Room).filter_by(room_code=lab_code).first()
            if not lab_room:
                lab_room = models.Room(
                    room_code=lab_code,
                    room_name=f"Computer Lab ({dept.department_id})",
                    capacity=80,
                    is_lab=True,
                    custodian_id=default_custodian_id,
                )
                db.add(lab_room)
                db.commit()
                db.refresh(lab_room)
            else:
                if int(lab_room.capacity or 0) < 80:
                    lab_room.capacity = 80
                    db.add(lab_room)
                    db.commit()

            # Ensure the room_department link exists so dept-based routing/preference checks succeed.
            if not db.query(models.RoomDepartment).filter_by(room_id=lecture_room.room_id, department_id=dept.department_id).first():
                db.add(models.RoomDepartment(room_id=lecture_room.room_id, department_id=dept.department_id, is_primary=True))
            if not db.query(models.RoomDepartment).filter_by(room_id=lab_room.room_id, department_id=dept.department_id).first():
                db.add(models.RoomDepartment(room_id=lab_room.room_id, department_id=dept.department_id, is_primary=True))
        db.commit()

        # 1a. Timeslots (ensure early so other seeds can reference them)
        print("Ensuring timeslots...")
        timeslots_data = [
            # 6 blocks per day = more flexibility for both LP and ASP.
            ("Monday", time(8, 0), time(9, 30), 1.5),
            ("Monday", time(9, 45), time(11, 15), 1.5),
            ("Monday", time(11, 30), time(13, 0), 1.5),
            ("Monday", time(13, 15), time(14, 45), 1.5),
            ("Monday", time(15, 0), time(16, 30), 1.5),
            ("Monday", time(16, 45), time(18, 15), 1.5),

            ("Tuesday", time(8, 0), time(9, 30), 1.5),
            ("Tuesday", time(9, 45), time(11, 15), 1.5),
            ("Tuesday", time(11, 30), time(13, 0), 1.5),
            ("Tuesday", time(13, 15), time(14, 45), 1.5),
            ("Tuesday", time(15, 0), time(16, 30), 1.5),
            ("Tuesday", time(16, 45), time(18, 15), 1.5),

            ("Wednesday", time(8, 0), time(9, 30), 1.5),
            ("Wednesday", time(9, 45), time(11, 15), 1.5),
            ("Wednesday", time(11, 30), time(13, 0), 1.5),
            ("Wednesday", time(13, 15), time(14, 45), 1.5),
            ("Wednesday", time(15, 0), time(16, 30), 1.5),
            ("Wednesday", time(16, 45), time(18, 15), 1.5),

            ("Thursday", time(8, 0), time(9, 30), 1.5),
            ("Thursday", time(9, 45), time(11, 15), 1.5),
            ("Thursday", time(11, 30), time(13, 0), 1.5),
            ("Thursday", time(13, 15), time(14, 45), 1.5),
            ("Thursday", time(15, 0), time(16, 30), 1.5),
            ("Thursday", time(16, 45), time(18, 15), 1.5),

            ("Friday", time(8, 0), time(9, 30), 1.5),
            ("Friday", time(9, 45), time(11, 15), 1.5),
            ("Friday", time(11, 30), time(13, 0), 1.5),
            ("Friday", time(13, 15), time(14, 45), 1.5),
            ("Friday", time(15, 0), time(16, 30), 1.5),
            ("Friday", time(16, 45), time(18, 15), 1.5),

            ("Saturday", time(8, 0), time(9, 30), 1.5),
            ("Saturday", time(9, 45), time(11, 15), 1.5),
            ("Saturday", time(11, 30), time(13, 0), 1.5),
            ("Saturday", time(13, 15), time(14, 45), 1.5),
            ("Saturday", time(15, 0), time(16, 30), 1.5),
            ("Saturday", time(16, 45), time(18, 15), 1.5),
        ]

        # Also seed mixed-duration slots aligned to the same start times.
        # This enables duration-aware lecture decomposition (1h / 1.5h / 2h).
        def _add_minutes(start: time, minutes: int) -> time | None:
            total = int(start.hour) * 60 + int(start.minute) + int(minutes)
            if total >= 24 * 60:
                return None
            return time(total // 60, total % 60)

        extra: list[tuple[str, time, time, float]] = []
        seen_start: set[tuple[str, time]] = set()
        for day, start, _end, _dur in timeslots_data:
            if (day, start) in seen_start:
                continue
            seen_start.add((day, start))
            for minutes, dur_h in ((60, 1.0), (120, 2.0)):
                end = _add_minutes(start, minutes)
                if end is None:
                    continue
                extra.append((day, start, end, float(dur_h)))

        timeslots_data = timeslots_data + extra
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
        # - Most professors: preferred only (soft); avoid hard fixed/forbidden in synthetic data.
        print("Ensuring professor timeslot constraints...")
        all_timeslots = db.query(models.Timeslot).filter(models.Timeslot.is_blocked == False).all()  # noqa: E712
        professors = db.query(models.Professor).all()
        if all_timeslots and professors:
            for prof in professors:
                existing_rows = (
                    db.query(models.ProfessorTimeslot)
                    .filter(models.ProfessorTimeslot.professor_id == prof.professor_id)
                    .count()
                )
                if existing_rows > 0:
                    continue

                preferred_slots = random.sample(all_timeslots, k=min(3, len(all_timeslots)))

                for ts in preferred_slots:
                    db.add(
                        models.ProfessorTimeslot(
                            professor_id=prof.professor_id,
                            timeslot_id=ts.timeslot_id,
                            constraint_type="preferred",
                            notes="seed: preferred",
                        )
                    )
            db.commit()

        # 3. Rooms (ensure enough inventory for feasibility)
        print("Ensuring rooms...")
        custodians = db.query(models.Custodian).all()
        target_rooms = 30
        # Deterministic inventory: ensure RM001..RM030 exist regardless of current room count.
        for i in range(1, target_rooms + 1):
            room_code = f"RM{i:03d}"
            existing = db.query(models.Room).filter_by(room_code=room_code).first()
            if existing:
                # Normalize low capacities upward to avoid "0 room candidates" for labs.
                if bool(existing.is_lab) and int(existing.capacity or 0) < 60:
                    existing.capacity = 60
                    db.add(existing)
                elif (not bool(existing.is_lab)) and int(existing.capacity or 0) < 75:
                    existing.capacity = 75
                    db.add(existing)
                continue

            # Wider range for better capacity testing.
            is_lab = random.choice([True, False])
            if is_lab:
                capacity = random.choice([60, 70, 80])
            else:
                capacity = random.choice([75, 100, 120, 150])
            db.add(
                models.Room(
                    room_code=room_code,
                    room_name=f"Room {i}",
                    capacity=capacity,
                    is_lab=is_lab,
                    custodian_id=random.choice(custodians).custodian_id if custodians else None,
                )
            )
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
                    pay_units=3,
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
            # Keep synthetic data schedulable under HC7/HC8/HC9 by giving meetings
            # a broad set of allowed timeslots. Overly narrow windows make the global
            # overlap + consecutive constraints frequently infeasible.

            # Recreate timeslot allowances for the seeded courses on every run.
            seeded_course_ids = [c.course_id for c in course_objs]
            if seeded_course_ids:
                db.query(models.CourseTimeslot).filter(models.CourseTimeslot.course_id.in_(seeded_course_ids)).delete(
                    synchronize_session=False
                )
                db.commit()

            for course in course_objs:
                # Lecture meeting type: broad allowed set; avoid required constraints.
                lecture_allowed = random.sample(all_timeslots, k=min(20, len(all_timeslots)))
                for ts in lecture_allowed:
                    db.add(
                        models.CourseTimeslot(
                            course_id=course.course_id,
                            timeslot_id=ts.timeslot_id,
                            meeting_type="lecture",
                            is_required=False,
                        )
                    )

                # Lab meeting type: only for courses with lab hours; prefer afternoon.
                if bool(getattr(course, "is_lab", False)) or int(getattr(course, "lab_hours", 0) or 0) > 0:
                    lab_allowed = random.sample(all_timeslots, k=min(15, len(all_timeslots)))
                    for ts in lab_allowed:
                        db.add(
                            models.CourseTimeslot(
                                course_id=course.course_id,
                                timeslot_id=ts.timeslot_id,
                                meeting_type="lab",
                                # Avoid hard-required lab timeslots; they can conflict with professor
                                # forbidden/fixed constraints and create unschedulable offerings.
                                is_required=False,
                            )
                        )
            db.commit()

        # 5. Course Offerings
        print("Creating course offerings...")
        profs = db.query(models.Professor).all()
        rooms = db.query(models.Room).all()
        max_any_capacity = max((int(r.capacity or 0) for r in rooms), default=50)
        max_lab_capacity = max((int(r.capacity or 0) for r in rooms if bool(r.is_lab)), default=30)

        # Target the term the UI typically uses by default.
        # Seed both semesters to ensure user can test either.
        terms = [(2025, 1), (2025, 2)]

        for course in course_objs:
            # Create 1-3 sections per course per selected term subset
            for academic_year, semester in terms:
                section_total = random.randint(1, 2)
                for section_num in range(1, section_total + 1):
                    section_id = f"{course.course_code[:6]}{section_num}"  # <= 10 chars

                    course_dept = db.query(models.CourseDepartment).filter_by(course_id=course.course_id, is_primary=True).first()
                    if not course_dept:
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

                    # A small fraction of offerings become oversize (to exercise auto-splitting),
                    # but keep it rare so the overall dataset stays schedulable.
                    if random.random() < 0.03:
                        oversize_high = max(base_high + 1, int(capacity_limit * 2))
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
                        department_id=course_dept.department_id,
                        academic_year=academic_year,
                        semester=semester,
                        section_id=section_id,
                        expected_student_count=expected,
                    )
                    db.add(offering)
        db.commit()

        # Rebalance professor assignments within each department for the target term.
        # This reduces global infeasibility under HC7/HC9 when a few professors are
        # randomly assigned too many meetings.
        try:
            target_offs = (
                db.query(models.CourseOffering)
                .join(models.Course, models.CourseOffering.course_id == models.Course.course_id)
                .filter(
                    models.CourseOffering.academic_year == target_academic_year,  # type: ignore[possibly-undefined]
                    models.CourseOffering.semester == target_semester,  # type: ignore[possibly-undefined]
                    models.CourseOffering.is_professor_locked == False,  # noqa: E712
                    models.Course.course_code.like("CS%"),
                )
                .all()
            )

            # Group offerings by their primary course department
            by_dept: dict[str, list[models.CourseOffering]] = {}
            for off in target_offs:
                course_dept = (
                    db.query(models.CourseDepartment)
                    .filter_by(course_id=off.course_id, is_primary=True)
                    .first()
                )
                if not course_dept:
                    continue
                by_dept.setdefault(course_dept.department_id, []).append(off)

            changed = 0
            for dept_id, offs in by_dept.items():
                dept_profs = [p for p in profs if p.department_id == dept_id]
                if not dept_profs:
                    continue
                dept_profs = sorted(dept_profs, key=lambda p: int(p.professor_id))
                offs_sorted = sorted(offs, key=lambda o: int(o.offering_id))
                for idx, off in enumerate(offs_sorted):
                    new_prof = dept_profs[idx % len(dept_profs)]
                    if off.professor_id != new_prof.professor_id:
                        off.professor_id = new_prof.professor_id
                        changed += 1
                        db.add(off)

            if changed:
                db.commit()
                print(f"Rebalanced professor assignments for {changed} offerings in {target_academic_year} S{target_semester}.")
        except Exception:
            db.rollback()

        # ------------------------------------------------------------------
        # Final normalization pass for the target term: clamp extreme values
        # ------------------------------------------------------------------
        try:
            rooms = db.query(models.Room).all()
            max_any_capacity = max((int(r.capacity or 0) for r in rooms), default=50)
            max_lab_capacity = max((int(r.capacity or 0) for r in rooms if bool(r.is_lab)), default=60)

            target_offs = (
                db.query(models.CourseOffering)
                .filter(
                    models.CourseOffering.academic_year == target_academic_year,  # type: ignore[possibly-undefined]
                    models.CourseOffering.semester == target_semester,  # type: ignore[possibly-undefined]
                )
                .all()
            )

            adjusted = 0
            for off in target_offs:
                course = off.course
                is_lab_course = bool(getattr(course, "is_lab", False)) or int(getattr(course, "lab_hours", 0) or 0) > 0
                capacity_limit = max_lab_capacity if is_lab_course else max_any_capacity
                capacity_limit = max(1, int(capacity_limit or 1))

                expected = int(getattr(off, "expected_student_count", 0) or 0)
                if expected <= 0:
                    off.expected_student_count = max(5, int(capacity_limit * 0.6))
                    adjusted += 1
                    continue

                # Hard cap: avoid pathological section explosion.
                hard_cap = int(capacity_limit * 2)
                if expected > hard_cap:
                    off.expected_student_count = hard_cap
                    adjusted += 1
                    continue

                # Reduce the number of oversize offerings so the term stays solvable.
                # Keep a small oversize fraction to exercise auto-splitting.
                if expected > capacity_limit and random.random() < 0.90:
                    off.expected_student_count = capacity_limit
                    adjusted += 1

            if adjusted:
                db.commit()
                print(f"Normalized expected_student_count for {adjusted} offerings in {target_academic_year} S{target_semester}.")
        except Exception:
            db.rollback()
        
        print("Large dataset seeded successfully!")

    except Exception as e:
        print(f"Error seeding data: {e}")
        db.rollback()
    finally:
        db.close()

if __name__ == "__main__":
    seed_large_data()
