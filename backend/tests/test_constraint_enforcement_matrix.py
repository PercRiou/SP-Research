from __future__ import annotations

import os
from datetime import time
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.database import Base
from app.solvers.asp_solver import run_asp_solver_from_db
from app.solvers.lp_solver import run_lp_solver_from_db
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


def _seed_single_meeting_case(session, *, course_code: str = "CPE310"):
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
    room_a = models.Room(
        room_code="R101",
        room_name="Room 101",
        capacity=40,
        is_lab=False,
    )
    room_b = models.Room(
        room_code="R102",
        room_name="Room 102",
        capacity=40,
        is_lab=False,
    )
    course = models.Course(
        course_code=course_code,
        course_name="Constraint Test Course",
        year_level=2,
        is_lab=False,
        units=1,
        pay_units=1,
        lecture_hours=1,
        lab_hours=0,
    )
    session.add_all([department, professor, room_a, room_b, course])
    session.flush()

    monday = models.Timeslot(
        day_of_week="Monday",
        start_time=time(7, 30),
        end_time=time(8, 30),
        duration_hours=1.0,
        is_blocked=False,
    )
    tuesday = models.Timeslot(
        day_of_week="Tuesday",
        start_time=time(7, 30),
        end_time=time(8, 30),
        duration_hours=1.0,
        is_blocked=False,
    )
    wednesday = models.Timeslot(
        day_of_week="Wednesday",
        start_time=time(7, 30),
        end_time=time(8, 30),
        duration_hours=1.0,
        is_blocked=False,
    )
    session.add_all([monday, tuesday, wednesday])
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
    session.commit()

    return {
        "department": department,
        "professor": professor,
        "room_a": room_a,
        "room_b": room_b,
        "course": course,
        "monday": monday,
        "tuesday": tuesday,
        "wednesday": wednesday,
        "offering": offering,
    }


def test_professor_fixed_timeslot_rejects_outside_fixed_slot():
    session = _build_session()
    try:
        data = _seed_single_meeting_case(session, course_code="CPE311")
        session.add(
            models.ProfessorTimeslot(
                professor_id=data["professor"].professor_id,
                timeslot_id=data["monday"].timeslot_id,
                constraint_type="fixed",
            )
        )
        session.commit()

        validator = ScheduleValidator(session)
        ok_valid, _, ok_code = validator.check_professor_timeslot_constraints(
            data["professor"].professor_id,
            data["monday"].timeslot_id,
        )
        bad_valid, _, bad_code = validator.check_professor_timeslot_constraints(
            data["professor"].professor_id,
            data["tuesday"].timeslot_id,
        )

        assert ok_valid is True
        assert ok_code is None
        assert bad_valid is False
        assert bad_code == "HC13"
    finally:
        session.close()


def test_course_timeslot_preference_only_rows_do_not_hard_block_validator():
    session = _build_session()
    try:
        data = _seed_single_meeting_case(session, course_code="CPE312")
        session.add(
            models.CourseTimeslot(
                course_id=data["course"].course_id,
                timeslot_id=data["monday"].timeslot_id,
                meeting_type="lecture",
                is_required=False,
            )
        )
        session.commit()

        validator = ScheduleValidator(session)
        valid, _, code = validator.check_course_timeslot_requirement(
            data["course"].course_id,
            data["tuesday"].timeslot_id,
            "lecture",
        )

        assert valid is True
        assert code is None
    finally:
        session.close()


def test_course_timeslot_manual_rejects_covered_slot_outside_allowed_set():
    session = _build_session()
    try:
        data = _seed_single_meeting_case(session, course_code="CPE313")
        session.add_all(
            [
                models.CourseTimeslot(
                    course_id=data["course"].course_id,
                    timeslot_id=data["monday"].timeslot_id,
                    meeting_type="lecture",
                    is_required=True,
                ),
                models.CourseTimeslot(
                    course_id=data["course"].course_id,
                    timeslot_id=data["tuesday"].timeslot_id,
                    meeting_type="lecture",
                    is_required=False,
                ),
            ]
        )
        session.commit()

        validator = ScheduleValidator(session)
        valid, _, code = validator.check_course_timeslot_requirement_manual(
            data["course"].course_id,
            "Monday",
            time(7, 30),
            time(9, 30),
            "lecture",
            covered_ids=[data["monday"].timeslot_id, data["wednesday"].timeslot_id],
        )

        assert valid is False
        assert code == "HC16"
    finally:
        session.close()


def test_course_room_policy_uses_any_rows_as_fallback():
    session = _build_session()
    try:
        data = _seed_single_meeting_case(session, course_code="CPE314")
        session.add_all(
            [
                models.CourseRoom(
                    course_id=data["course"].course_id,
                    room_id=data["room_a"].room_id,
                    meeting_type="any",
                    is_preferred=True,
                ),
                models.CourseRoom(
                    course_id=data["course"].course_id,
                    room_id=data["room_b"].room_id,
                    meeting_type="any",
                    is_preferred=False,
                ),
            ]
        )
        session.commit()

        validator = ScheduleValidator(session)
        allowed_rooms, preferred_rooms = validator._get_course_room_policy(
            data["course"].course_id,
            "lecture",
        )

        assert allowed_rooms == {data["room_a"].room_id, data["room_b"].room_id}
        assert preferred_rooms == {data["room_a"].room_id}
    finally:
        session.close()


def test_asp_solver_respects_required_course_timeslot():
    session = _build_session()
    try:
        data = _seed_single_meeting_case(session, course_code="CPE315")
        session.add(
            models.CourseTimeslot(
                course_id=data["course"].course_id,
                timeslot_id=data["tuesday"].timeslot_id,
                meeting_type="lecture",
                is_required=True,
            )
        )
        solver_run = models.SolverRun(
            academic_year=2025,
            semester=1,
            solver_type="asp",
            status="running",
        )
        session.add(solver_run)
        session.commit()
        session.refresh(solver_run)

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

        schedules = (
            session.query(models.GeneratedSchedule)
            .filter(models.GeneratedSchedule.solver_run_id == solver_run.solver_run_id)
            .all()
        )

        assert result.status == "completed", result.error_message
        assert len(schedules) == 1
        assert schedules[0].timeslot_id == data["tuesday"].timeslot_id
    finally:
        session.close()


def test_lp_solver_respects_required_course_timeslot():
    session = _build_session()
    try:
        data = _seed_single_meeting_case(session, course_code="CPE316")
        session.add(
            models.CourseTimeslot(
                course_id=data["course"].course_id,
                timeslot_id=data["tuesday"].timeslot_id,
                meeting_type="lecture",
                is_required=True,
            )
        )
        solver_run = models.SolverRun(
            academic_year=2025,
            semester=1,
            solver_type="lp",
            status="running",
        )
        session.add(solver_run)
        session.commit()
        session.refresh(solver_run)

        result = run_lp_solver_from_db(
            session,
            academic_year=2025,
            semester=1,
            solver_run=solver_run,
            time_limit_seconds=45,
        )

        schedules = (
            session.query(models.GeneratedSchedule)
            .filter(models.GeneratedSchedule.solver_run_id == solver_run.solver_run_id)
            .all()
        )

        assert result.status == "completed", result.error_message
        assert len(schedules) == 1
        assert schedules[0].timeslot_id == data["tuesday"].timeslot_id
    finally:
        session.close()


def test_asp_solver_respects_allowed_course_room():
    session = _build_session()
    try:
        data = _seed_single_meeting_case(session, course_code="CPE317")
        session.add(
            models.CourseRoom(
                course_id=data["course"].course_id,
                room_id=data["room_b"].room_id,
                meeting_type="lecture",
                is_preferred=False,
            )
        )
        solver_run = models.SolverRun(
            academic_year=2025,
            semester=1,
            solver_type="asp",
            status="running",
        )
        session.add(solver_run)
        session.commit()
        session.refresh(solver_run)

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

        schedules = (
            session.query(models.GeneratedSchedule)
            .filter(models.GeneratedSchedule.solver_run_id == solver_run.solver_run_id)
            .all()
        )

        assert result.status == "completed", result.error_message
        assert len(schedules) == 1
        assert schedules[0].room_id == data["room_b"].room_id
    finally:
        session.close()


def test_lp_solver_respects_allowed_course_room():
    session = _build_session()
    try:
        data = _seed_single_meeting_case(session, course_code="CPE318")
        session.add(
            models.CourseRoom(
                course_id=data["course"].course_id,
                room_id=data["room_b"].room_id,
                meeting_type="lecture",
                is_preferred=False,
            )
        )
        solver_run = models.SolverRun(
            academic_year=2025,
            semester=1,
            solver_type="lp",
            status="running",
        )
        session.add(solver_run)
        session.commit()
        session.refresh(solver_run)

        result = run_lp_solver_from_db(
            session,
            academic_year=2025,
            semester=1,
            solver_run=solver_run,
            time_limit_seconds=45,
        )

        schedules = (
            session.query(models.GeneratedSchedule)
            .filter(models.GeneratedSchedule.solver_run_id == solver_run.solver_run_id)
            .all()
        )

        assert result.status == "completed", result.error_message
        assert len(schedules) == 1
        assert schedules[0].room_id == data["room_b"].room_id
    finally:
        session.close()
