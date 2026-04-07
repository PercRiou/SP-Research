import os
from datetime import time
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.database import Base
from app.solvers.lp_solver import run_lp_solver_from_db
from app.solvers.asp_solver import run_asp_solver_from_db
from app.validators import ScheduleValidator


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


def test_validator_rejects_exact_forbidden_professor_timeslot():
    session = _build_session()
    try:
        session.add(models.Department(department_id="CPE", department_code="CPE", department_name="Computer Engineering"))
        session.flush()

        professor = models.Professor(
            employee_id="P001",
            first_name="Ada",
            last_name="Lovelace",
            department_id="CPE",
            min_teaching_units=0,
            max_teaching_units=12,
        )
        session.add(professor)
        session.flush()

        forbidden_slot = models.Timeslot(
            day_of_week="Monday",
            start_time=time(8, 30),
            end_time=time(9, 30),
            duration_hours=1.0,
            is_blocked=False,
        )
        session.add(forbidden_slot)
        session.flush()

        session.add(
            models.ProfessorTimeslot(
                professor_id=professor.professor_id,
                timeslot_id=forbidden_slot.timeslot_id,
                constraint_type="forbidden",
            )
        )
        session.commit()

        validator = ScheduleValidator(session)
        valid, _, code = validator.check_professor_timeslot_constraints(
            professor.professor_id,
            forbidden_slot.timeslot_id,
        )

        assert valid is False
        assert code == "HC13"
    finally:
        session.close()


def test_validator_allows_noon_boundary_when_only_longer_slot_is_forbidden():
    session = _build_session()
    try:
        session.add(models.Department(department_id="CPE", department_code="CPE", department_name="Computer Engineering"))
        session.flush()

        professor = models.Professor(
            employee_id="P001",
            first_name="Ada",
            last_name="Lovelace",
            department_id="CPE",
            min_teaching_units=0,
            max_teaching_units=12,
        )
        session.add(professor)
        session.flush()

        forbidden_slot = models.Timeslot(
            day_of_week="Monday",
            start_time=time(10, 30),
            end_time=time(13, 30),
            duration_hours=3.0,
            is_blocked=False,
        )
        scheduled_slot = models.Timeslot(
            day_of_week="Monday",
            start_time=time(12, 0),
            end_time=time(13, 30),
            duration_hours=1.5,
            is_blocked=False,
        )
        session.add_all([forbidden_slot, scheduled_slot])
        session.flush()

        session.add(
            models.ProfessorTimeslot(
                professor_id=professor.professor_id,
                timeslot_id=forbidden_slot.timeslot_id,
                constraint_type="forbidden",
            )
        )
        session.commit()

        validator = ScheduleValidator(session)
        valid, _, code = validator.check_professor_timeslot_constraints(
            professor.professor_id,
            scheduled_slot.timeslot_id,
        )

        assert valid is True
        assert code is None
    finally:
        session.close()


def test_manual_validator_rejects_exact_long_forbidden_even_when_covering_chain_prefers_shorter_slots():
    session = _build_session()
    try:
        session.add(models.Department(department_id="CPE", department_code="CPE", department_name="Computer Engineering"))
        session.flush()

        professor = models.Professor(
            employee_id="P001",
            first_name="Ada",
            last_name="Lovelace",
            department_id="CPE",
            min_teaching_units=0,
            max_teaching_units=12,
        )
        session.add(professor)
        session.flush()

        short_a = models.Timeslot(
            day_of_week="Monday",
            start_time=time(10, 30),
            end_time=time(12, 0),
            duration_hours=1.5,
            is_blocked=False,
        )
        short_b = models.Timeslot(
            day_of_week="Monday",
            start_time=time(12, 0),
            end_time=time(13, 30),
            duration_hours=1.5,
            is_blocked=False,
        )
        exact_forbidden = models.Timeslot(
            day_of_week="Monday",
            start_time=time(10, 30),
            end_time=time(13, 30),
            duration_hours=3.0,
            is_blocked=False,
        )
        session.add_all([short_a, short_b, exact_forbidden])
        session.flush()

        session.add(
            models.ProfessorTimeslot(
                professor_id=professor.professor_id,
                timeslot_id=exact_forbidden.timeslot_id,
                constraint_type="forbidden",
            )
        )
        session.commit()

        validator = ScheduleValidator(session)
        covered_ids = validator._find_covering_timeslot_ids_for_interval(
            "Monday",
            time(10, 30),
            time(13, 30),
            include_blocked=True,
        )

        assert exact_forbidden.timeslot_id not in covered_ids

        valid, _, code = validator.check_professor_timeslot_constraints_manual(
            professor.professor_id,
            "Monday",
            time(10, 30),
            time(13, 30),
            covered_ids=covered_ids,
        )

        assert valid is False
        assert code == "HC13"
    finally:
        session.close()


def test_manual_validator_allows_noon_boundary_when_only_longer_slot_is_forbidden():
    session = _build_session()
    try:
        session.add(models.Department(department_id="CPE", department_code="CPE", department_name="Computer Engineering"))
        session.flush()

        professor = models.Professor(
            employee_id="P001",
            first_name="Ada",
            last_name="Lovelace",
            department_id="CPE",
            min_teaching_units=0,
            max_teaching_units=12,
        )
        session.add(professor)
        session.flush()

        forbidden_slot = models.Timeslot(
            day_of_week="Monday",
            start_time=time(10, 30),
            end_time=time(13, 30),
            duration_hours=3.0,
            is_blocked=False,
        )
        allowed_a = models.Timeslot(
            day_of_week="Monday",
            start_time=time(12, 0),
            end_time=time(13, 30),
            duration_hours=1.5,
            is_blocked=False,
        )
        allowed_b = models.Timeslot(
            day_of_week="Monday",
            start_time=time(13, 30),
            end_time=time(15, 0),
            duration_hours=1.5,
            is_blocked=False,
        )
        session.add_all([forbidden_slot, allowed_a, allowed_b])
        session.flush()

        session.add(
            models.ProfessorTimeslot(
                professor_id=professor.professor_id,
                timeslot_id=forbidden_slot.timeslot_id,
                constraint_type="forbidden",
            )
        )
        session.commit()

        validator = ScheduleValidator(session)
        covered_ids = validator._find_covering_timeslot_ids_for_interval(
            "Monday",
            time(12, 0),
            time(15, 0),
            include_blocked=True,
        )

        valid, _, code = validator.check_professor_timeslot_constraints_manual(
            professor.professor_id,
            "Monday",
            time(12, 0),
            time(15, 0),
            covered_ids=covered_ids,
        )

        assert valid is True
        assert code is None
    finally:
        session.close()


def test_asp_solver_allows_noon_boundary_slot_when_only_longer_forbidden_slot_exists():
    session = _build_session()
    try:
        department = models.Department(
            department_id="CPE",
            department_code="CPE",
            department_name="Computer Engineering",
        )
        professor = models.Professor(
            employee_id="P001",
            first_name="Ada",
            last_name="Lovelace",
            department_id="CPE",
            min_teaching_units=0,
            max_teaching_units=12,
        )
        room = models.Room(
            room_code="R101",
            room_name="Room 101",
            capacity=40,
            is_lab=False,
        )
        course = models.Course(
            course_code="CPE200",
            course_name="Discrete Structures",
            year_level=2,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
        )
        solver_run = models.SolverRun(
            academic_year=2025,
            semester=1,
            solver_type="asp",
            status="pending",
        )
        session.add_all([department, professor, room, course, solver_run])
        session.flush()

        monday_allowed = models.Timeslot(
            day_of_week="Monday",
            start_time=time(12, 0),
            end_time=time(15, 0),
            duration_hours=3.0,
            is_blocked=False,
        )
        monday_forbidden = models.Timeslot(
            day_of_week="Monday",
            start_time=time(10, 30),
            end_time=time(13, 30),
            duration_hours=3.0,
            is_blocked=False,
        )
        session.add_all([monday_allowed, monday_forbidden])
        session.flush()

        offering = models.CourseOffering(
            course_id=course.course_id,
            professor_id=professor.professor_id,
            is_professor_locked=True,
            department_id=department.department_id,
            academic_year=2025,
            semester=1,
            section_id="A",
            expected_student_count=30,
        )
        session.add(offering)
        session.flush()

        session.add(
            models.CourseOfferingProfessor(
                offering_id=offering.offering_id,
                professor_id=professor.professor_id,
            )
        )
        session.add(
            models.ProfessorTimeslot(
                professor_id=professor.professor_id,
                timeslot_id=monday_forbidden.timeslot_id,
                constraint_type="forbidden",
            )
        )
        session.commit()

        with patch.dict(
            os.environ,
            {
                "ASP_PRIORITIZE_FEASIBILITY": "0",
                "ASP_USE_IGNORE_AFTER_UNKNOWN": "0",
                "ASP_AUTO_RELAX_ON_INFEASIBLE": "0",
            },
            clear=False,
        ):
                result = run_asp_solver_from_db(
                    session,
                    academic_year=2025,
                    semester=1,
                    solver_run=solver_run,
                    time_limit_seconds=45,
                )

        assert result.status == "completed", result.error_message

        schedules = (
            session.query(models.GeneratedSchedule)
            .filter(models.GeneratedSchedule.solver_run_id == solver_run.solver_run_id)
            .all()
        )
        assert len(schedules) == 1
        assert schedules[0].day_of_week == "Monday"
        assert schedules[0].timeslot_id == monday_allowed.timeslot_id
    finally:
        session.close()


def test_lp_solver_allows_noon_boundary_slot_when_only_longer_forbidden_slot_exists():
    session = _build_session()
    try:
        department = models.Department(
            department_id="CPE",
            department_code="CPE",
            department_name="Computer Engineering",
        )
        professor = models.Professor(
            employee_id="P001",
            first_name="Ada",
            last_name="Lovelace",
            department_id="CPE",
            min_teaching_units=0,
            max_teaching_units=12,
        )
        room = models.Room(
            room_code="R101",
            room_name="Room 101",
            capacity=40,
            is_lab=False,
        )
        course = models.Course(
            course_code="CPE201",
            course_name="Logic Design",
            year_level=2,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
        )
        solver_run = models.SolverRun(
            academic_year=2025,
            semester=1,
            solver_type="lp",
            status="running",
        )
        session.add_all([department, professor, room, course, solver_run])
        session.flush()

        monday_allowed = models.Timeslot(
            day_of_week="Monday",
            start_time=time(12, 0),
            end_time=time(15, 0),
            duration_hours=3.0,
            is_blocked=False,
        )
        monday_forbidden = models.Timeslot(
            day_of_week="Monday",
            start_time=time(10, 30),
            end_time=time(13, 30),
            duration_hours=3.0,
            is_blocked=False,
        )
        session.add_all([monday_allowed, monday_forbidden])
        session.flush()

        offering = models.CourseOffering(
            course_id=course.course_id,
            professor_id=professor.professor_id,
            is_professor_locked=True,
            department_id=department.department_id,
            academic_year=2025,
            semester=1,
            section_id="B",
            expected_student_count=30,
        )
        session.add(offering)
        session.flush()

        session.add(
            models.CourseOfferingProfessor(
                offering_id=offering.offering_id,
                professor_id=professor.professor_id,
            )
        )
        session.add(
            models.ProfessorTimeslot(
                professor_id=professor.professor_id,
                timeslot_id=monday_forbidden.timeslot_id,
                constraint_type="forbidden",
            )
        )
        session.commit()

        with patch.dict(
            os.environ,
            {
                "LP_AUTO_RELAX_ON_INFEASIBLE": "0",
                "LP_HIGHS_MSG": "0",
            },
            clear=False,
        ):
            result = run_lp_solver_from_db(
                session,
                academic_year=2025,
                semester=1,
                solver_run=solver_run,
                time_limit_seconds=30,
            )

        assert result.status == "completed", result.error_message

        schedules = (
            session.query(models.GeneratedSchedule)
            .filter(models.GeneratedSchedule.solver_run_id == solver_run.solver_run_id)
            .all()
        )
        assert len(schedules) == 1
        assert schedules[0].day_of_week == "Monday"
        assert schedules[0].timeslot_id == monday_allowed.timeslot_id
    finally:
        session.close()
