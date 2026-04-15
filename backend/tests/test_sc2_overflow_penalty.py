from datetime import time

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.database import Base
from app.routers.manual_upload import _build_persisted_upload_violation_report


def _build_session():
    seen_index_names: set[str] = set()
    for table in Base.metadata.tables.values():
        for index in table.indexes:
            if not index.name:
                continue
            if index.name in seen_index_names:
                index.name = f"{table.name}_{index.name}"
            seen_index_names.add(index.name)

    engine = create_engine("sqlite:///:memory:")
    TestingSessionLocal = sessionmaker(bind=engine)
    Base.metadata.create_all(bind=engine)
    return TestingSessionLocal()


def test_sc2_penalty_uses_base_penalty_in_upload_violations():
    session = _build_session()
    try:
        # Rule SC2 worth 10 points
        sc2_rule = models.ViolationRule(
            rule_code="SC2",
            rule_name="SC2",
            constraint_type="soft",
            enabled=True,
            penalty_points=10,
            description="SC2",
        )
        session.add(sc2_rule)

        # Minimal base entities
        dept = models.Department(department_id="CPE", department_code="CPE", department_name="CPE")
        prof = models.Professor(
            employee_id="P001",
            first_name="Alpha",
            last_name="Teacher",
            department_id="CPE",
            min_teaching_units=0,
            max_teaching_units=3,  # cap is 3 units
        )
        room = models.Room(room_code="R101", room_name="Room 101", capacity=45, is_lab=False)
        upload = models.ManualScheduleUpload(filename="manual.csv", academic_year=2025, semester=1, completeness_score=100.0)
        session.add_all([dept, prof, room, upload])
        session.flush()

        # Three 3-unit offerings for the same professor => total 9 units, cap 3.
        # Overflow offerings beyond cap (deterministic order) = 2.
        offerings = []
        schedules = []
        for idx in range(3):
            course = models.Course(
                course_code=f"CPE10{idx}",
                course_name=f"Course {idx}",
                year_level=2,
                is_lab=False,
                units=3,
                pay_units=3,
                lecture_hours=3,
                lab_hours=0,
            )
            session.add(course)
            session.flush()

            offering = models.CourseOffering(
                course_id=course.course_id,
                professor_id=prof.professor_id,
                is_professor_locked=True,
                department_id="CPE",
                academic_year=2025,
                semester=1,
                section_id=f"S{idx}",
                lecture_pattern="M",
            )
            session.add(offering)
            session.flush()
            offerings.append(offering)

            schedules.append(
                models.GeneratedSchedule(
                    offering_id=offering.offering_id,
                    room_id=room.room_id,
                    day_of_week="Monday",
                    start_time=time(7, 30),
                    end_time=time(9, 0),
                    timeslot_id=None,
                    meeting_type="lecture",
                    schedule_source="manual",
                    upload_id=upload.upload_id,
                )
            )

        session.add_all(schedules)
        session.flush()

        # Insert a single SC2 violation row (mirrors "shortened" SC2 behavior)
        session.add(
            models.ScheduleViolation(
                schedule_id=schedules[0].schedule_id,
                rule_id=sc2_rule.rule_id,
                violation_details="Teacher total teaching pay units 9 exceeds 3",
            )
        )
        session.commit()

        payload = _build_persisted_upload_violation_report(upload.upload_id, session)

        assert payload is not None
        assert len(payload["violations"]) == 1
        # SC2 uses base penalty (no overflow multiplier) for consistency
        # with get_solver_run_violations and recount_run_totals
        assert int(payload["total_penalty_points"]) == 10

        sc2_rows = [v for v in payload["violations"] if (v.get("rule_code") or "").upper() == "SC2"]
        assert len(sc2_rows) == 1
        assert int(sc2_rows[0]["penalty_points_override"]) == 10
    finally:
        session.close()
