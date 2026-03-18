from datetime import time

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.database import Base
from app.solvers.shared import build_professor_override_map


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
    testing_session_local = sessionmaker(bind=engine)
    Base.metadata.create_all(bind=engine)
    return testing_session_local()


def test_build_professor_override_map_balances_same_candidate_pool():
    session = _build_session()
    try:
        session.add(models.Department(department_id="CE", department_code="CE", department_name="Civil Engineering"))
        session.flush()

        professor_1 = models.Professor(
            employee_id="P1",
            first_name="Alpha",
            last_name="One",
            department_id="CE",
            min_teaching_units=0,
            max_teaching_units=15,
        )
        professor_2 = models.Professor(
            employee_id="P2",
            first_name="Beta",
            last_name="Two",
            department_id="CE",
            min_teaching_units=0,
            max_teaching_units=15,
        )
        course_a = models.Course(
            course_code="CE101",
            course_name="Course A",
            year_level=1,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
        )
        course_b = models.Course(
            course_code="CE102",
            course_name="Course B",
            year_level=1,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
        )
        session.add_all([professor_1, professor_2, course_a, course_b])
        session.flush()

        offering_a = models.CourseOffering(
            course_id=course_a.course_id,
            professor_id=None,
            is_professor_locked=False,
            department_id="CE",
            academic_year=2025,
            semester=2,
            section_id="A",
        )
        offering_b = models.CourseOffering(
            course_id=course_b.course_id,
            professor_id=None,
            is_professor_locked=False,
            department_id="CE",
            academic_year=2025,
            semester=2,
            section_id="B",
        )
        session.add_all([offering_a, offering_b])
        session.flush()

        overrides, _ = build_professor_override_map([offering_a, offering_b], [professor_1, professor_2])

        assert overrides[int(offering_a.offering_id)] != overrides[int(offering_b.offering_id)]
    finally:
        session.close()


def test_build_professor_override_map_prefers_same_department_before_other_department():
    session = _build_session()
    try:
        session.add_all([
            models.Department(department_id="BIO", department_code="BIO", department_name="Biology"),
            models.Department(department_id="CE", department_code="CE", department_name="Civil Engineering"),
        ])
        session.flush()

        professor_other = models.Professor(
            employee_id="P1",
            first_name="Alpha",
            last_name="Other",
            department_id="CE",
            min_teaching_units=0,
            max_teaching_units=15,
        )
        professor_same = models.Professor(
            employee_id="P2",
            first_name="Beta",
            last_name="Same",
            department_id="BIO",
            min_teaching_units=0,
            max_teaching_units=15,
        )
        course = models.Course(
            course_code="BIO101",
            course_name="Biology",
            year_level=1,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
        )
        session.add_all([professor_other, professor_same, course])
        session.flush()

        offering = models.CourseOffering(
            course_id=course.course_id,
            professor_id=None,
            is_professor_locked=False,
            department_id="BIO",
            academic_year=2025,
            semester=2,
            section_id="A",
        )
        session.add(offering)
        session.flush()

        overrides, _ = build_professor_override_map([offering], [professor_other, professor_same])

        assert overrides[int(offering.offering_id)] == int(professor_same.professor_id)
    finally:
        session.close()


def test_build_professor_override_map_avoids_reusing_same_historical_fallback_professor():
    session = _build_session()
    try:
        session.add(models.Department(department_id="ECE", department_code="ECE", department_name="Electronics Engineering"))
        session.flush()

        professor_historical = models.Professor(
            employee_id="P1",
            first_name="Carlo Giovanni",
            last_name="Olivan",
            department_id="ECE",
            min_teaching_units=0,
            max_teaching_units=15,
        )
        professor_fresh = models.Professor(
            employee_id="P2",
            first_name="Mariam Angela",
            last_name="Caning",
            department_id="ECE",
            min_teaching_units=0,
            max_teaching_units=15,
        )
        old_course = models.Course(
            course_code="ECE001",
            course_name="Historical Course",
            year_level=1,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
        )
        new_course = models.Course(
            course_code="ECE002",
            course_name="New Course",
            year_level=1,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
        )
        room = models.Room(room_code="R101", room_name="Room 101", capacity=40, is_lab=False)
        session.add_all([professor_historical, professor_fresh, old_course, new_course, room])
        session.flush()

        old_offering = models.CourseOffering(
            course_id=old_course.course_id,
            professor_id=None,
            is_professor_locked=False,
            department_id="ECE",
            academic_year=2025,
            semester=2,
            section_id="OLD",
        )
        new_offering = models.CourseOffering(
            course_id=new_course.course_id,
            professor_id=None,
            is_professor_locked=False,
            department_id="ECE",
            academic_year=2025,
            semester=2,
            section_id="NEW",
        )
        prior_run = models.SolverRun(academic_year=2025, semester=2, solver_type="lp", status="completed")
        session.add_all([old_offering, new_offering, prior_run])
        session.flush()

        prior_schedule = models.GeneratedSchedule(
            offering_id=old_offering.offering_id,
            professor_id_snapshot=professor_historical.professor_id,
            professor_name_snapshot="Olivan, Carlo Giovanni",
            room_id=room.room_id,
            day_of_week="Monday",
            start_time=time(7, 30),
            end_time=time(9, 0),
            meeting_type="lecture",
            meeting_instance=1,
            schedule_source="automated",
            solver_run_id=prior_run.solver_run_id,
        )
        session.add(prior_schedule)
        session.commit()

        overrides, _ = build_professor_override_map([new_offering], [professor_historical, professor_fresh], session)

        assert overrides[int(new_offering.offering_id)] == int(professor_fresh.professor_id)
    finally:
        session.close()


def test_build_professor_override_map_avoids_same_offering_same_professor_repeat():
    session = _build_session()
    try:
        session.add(models.Department(department_id="ECE", department_code="ECE", department_name="Electronics Engineering"))
        session.flush()

        professor_repeat = models.Professor(
            employee_id="P1",
            first_name="Carlo Giovanni",
            last_name="Olivan",
            department_id="ECE",
            min_teaching_units=0,
            max_teaching_units=15,
        )
        professor_alternative = models.Professor(
            employee_id="P2",
            first_name="Gilbert",
            last_name="Detera",
            department_id="ECE",
            min_teaching_units=0,
            max_teaching_units=15,
        )
        course = models.Course(
            course_code="ECE004",
            course_name="Networks",
            year_level=1,
            is_lab=False,
            units=6,
            pay_units=6,
            lecture_hours=3,
            lab_hours=3,
        )
        room = models.Room(room_code="R101", room_name="Room 101", capacity=40, is_lab=False)
        prior_run = models.SolverRun(academic_year=2025, semester=2, solver_type="asp", status="completed")
        session.add_all([professor_repeat, professor_alternative, course, room, prior_run])
        session.flush()

        offering = models.CourseOffering(
            course_id=course.course_id,
            professor_id=None,
            is_professor_locked=False,
            department_id="ECE",
            academic_year=2025,
            semester=2,
            section_id="GE41",
        )
        session.add(offering)
        session.flush()

        prior_schedule = models.GeneratedSchedule(
            offering_id=offering.offering_id,
            professor_id_snapshot=professor_repeat.professor_id,
            professor_name_snapshot="Olivan, Carlo Giovanni",
            room_id=room.room_id,
            day_of_week="Monday",
            start_time=time(7, 30),
            end_time=time(9, 0),
            meeting_type="lecture",
            meeting_instance=1,
            schedule_source="automated",
            solver_run_id=prior_run.solver_run_id,
        )
        session.add(prior_schedule)
        session.commit()

        overrides, _ = build_professor_override_map([offering], [professor_repeat, professor_alternative], session)

        assert overrides[int(offering.offering_id)] == int(professor_alternative.professor_id)
    finally:
        session.close()