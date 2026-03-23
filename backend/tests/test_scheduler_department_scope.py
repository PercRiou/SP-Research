import pytest
from fastapi import BackgroundTasks
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from datetime import time

from app import models
from app.database import Base
from app.routers.offerings import list_course_offerings
from app.routers.scheduler import (
    _query_offerings_for_term,
    _serialize_solver_run,
    get_solver_run_violations,
    list_solver_runs,
    trigger_solver_run,
)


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


def _seed_offerings(session):
    cpe = models.Department(department_id="CPE", department_code="CPE", department_name="Computer Engineering")
    ece = models.Department(department_id="ECE", department_code="ECE", department_name="Electronics Engineering")
    session.add_all([cpe, ece])
    session.flush()

    cpe_course = models.Course(
        course_code="CPE101",
        course_name="Intro to CPE",
        year_level=1,
        is_lab=False,
        units=3,
        pay_units=3,
        lecture_hours=3,
        lab_hours=0,
    )
    ece_course = models.Course(
        course_code="ECE101",
        course_name="Intro to ECE",
        year_level=1,
        is_lab=False,
        units=3,
        pay_units=3,
        lecture_hours=3,
        lab_hours=0,
    )
    session.add_all([cpe_course, ece_course])
    session.flush()

    cpe_offering = models.CourseOffering(
        course_id=cpe_course.course_id,
        professor_id=None,
        is_professor_locked=False,
        department_id="CPE",
        academic_year=2025,
        semester=1,
        section_id="A",
    )
    ece_offering = models.CourseOffering(
        course_id=ece_course.course_id,
        professor_id=None,
        is_professor_locked=False,
        department_id="ECE",
        academic_year=2025,
        semester=1,
        section_id="A",
    )
    session.add_all([cpe_offering, ece_offering])
    session.commit()


def test_query_offerings_for_term_can_filter_by_department():
    session = _build_session()
    try:
        _seed_offerings(session)

        all_offerings = _query_offerings_for_term(session, academic_year=2025, semester=1)
        cpe_offerings = _query_offerings_for_term(session, academic_year=2025, semester=1, department_id="CPE")

        assert len(all_offerings) == 2
        assert len(cpe_offerings) == 1
        assert cpe_offerings[0].department_id == "CPE"
    finally:
        session.close()


def test_query_offerings_for_term_can_filter_by_department_group():
    session = _build_session()
    try:
        _seed_offerings(session)

        grouped_offerings = _query_offerings_for_term(
            session,
            academic_year=2025,
            semester=1,
            department_ids=["CPE", "ECE"],
        )

        assert len(grouped_offerings) == 2
        assert {offering.department_id for offering in grouped_offerings} == {"CPE", "ECE"}
    finally:
        session.close()


def test_list_course_offerings_supports_department_filter():
    session = _build_session()
    try:
        _seed_offerings(session)

        offerings = list_course_offerings(
            skip=0,
            limit=50,
            academic_year=2025,
            semester=1,
            course_id=None,
            professor_id=None,
            department_id="ECE",
            db=session,
        )

        assert len(offerings) == 1
        assert offerings[0].department_id == "ECE"
    finally:
        session.close()


def test_list_course_offerings_supports_grouped_department_filter():
    session = _build_session()
    try:
        _seed_offerings(session)

        offerings = list_course_offerings(
            skip=0,
            limit=50,
            academic_year=2025,
            semester=1,
            course_id=None,
            professor_id=None,
            department_id=None,
            department_ids_csv="CPE,ECE",
            db=session,
        )

        assert len(offerings) == 2
        assert {offering.department_id for offering in offerings} == {"CPE", "ECE"}
    finally:
        session.close()


def test_trigger_solver_run_records_optional_department_scope():
    session = _build_session()
    try:
        session.add(models.Department(department_id="CPE", department_code="CPE", department_name="Computer Engineering"))
        session.commit()

        scoped_tasks = BackgroundTasks()
        scoped_run = trigger_solver_run(
            academic_year=2025,
            semester=1,
            department_id="CPE",
            solver_type="lp",
            time_limit_seconds=600,
            background_tasks=scoped_tasks,
            db=session,
        )

        global_tasks = BackgroundTasks()
        global_run = trigger_solver_run(
            academic_year=2025,
            semester=2,
            department_id=None,
            solver_type="lp",
            time_limit_seconds=600,
            background_tasks=global_tasks,
            db=session,
        )

        assert scoped_run.department_id == "CPE"
        assert scoped_run.status == "running"
        assert len(scoped_tasks.tasks) == 1

        assert global_run.department_id is None
        assert global_run.status == "running"
        assert len(global_tasks.tasks) == 1
    finally:
        session.close()


def test_trigger_solver_run_records_department_group_scope():
    session = _build_session()
    try:
        session.add_all([
            models.Department(department_id="CPE", department_code="CPE", department_name="Computer Engineering"),
            models.Department(department_id="ECE", department_code="ECE", department_name="Electronics Engineering"),
        ])
        session.commit()

        grouped_tasks = BackgroundTasks()
        grouped_run = trigger_solver_run(
            academic_year=2025,
            semester=1,
            department_ids=["CPE", "ECE"],
            solver_type="lp",
            time_limit_seconds=600,
            background_tasks=grouped_tasks,
            db=session,
        )

        assert grouped_run.department_id is None
        assert grouped_run.department_ids == ["CPE", "ECE"]
        assert grouped_run.status == "running"
        assert len(grouped_tasks.tasks) == 1
    finally:
        session.close()


def test_trigger_solver_run_allows_parallel_non_overlapping_department_scopes():
    session = _build_session()
    try:
        session.add_all([
            models.Department(department_id="CPE", department_code="CPE", department_name="Computer Engineering"),
            models.Department(department_id="ECE", department_code="ECE", department_name="Electronics Engineering"),
        ])
        session.commit()

        cpe_tasks = BackgroundTasks()
        cpe_run = trigger_solver_run(
            academic_year=2025,
            semester=1,
            department_id="CPE",
            solver_type="lp",
            time_limit_seconds=600,
            background_tasks=cpe_tasks,
            db=session,
        )

        ece_tasks = BackgroundTasks()
        ece_run = trigger_solver_run(
            academic_year=2025,
            semester=1,
            department_id="ECE",
            solver_type="lp",
            time_limit_seconds=600,
            background_tasks=ece_tasks,
            db=session,
        )

        assert cpe_run.department_ids == ["CPE"]
        assert ece_run.department_ids == ["ECE"]
        assert cpe_run.status == "running"
        assert ece_run.status == "running"
        assert len(cpe_tasks.tasks) == 1
        assert len(ece_tasks.tasks) == 1
    finally:
        session.close()


def test_trigger_solver_run_rejects_overlapping_department_scopes():
    session = _build_session()
    try:
        session.add_all([
            models.Department(department_id="CPE", department_code="CPE", department_name="Computer Engineering"),
            models.Department(department_id="ECE", department_code="ECE", department_name="Electronics Engineering"),
        ])
        session.commit()

        grouped_tasks = BackgroundTasks()
        trigger_solver_run(
            academic_year=2025,
            semester=1,
            department_ids=["CPE", "ECE"],
            solver_type="lp",
            time_limit_seconds=600,
            force=False,
            background_tasks=grouped_tasks,
            db=session,
        )

        with pytest.raises(HTTPException) as exc_info:
            trigger_solver_run(
                academic_year=2025,
                semester=1,
                department_id="ECE",
                solver_type="lp",
                time_limit_seconds=600,
                force=False,
                background_tasks=BackgroundTasks(),
                db=session,
            )

        assert exc_info.value.status_code == 409
        assert "overlapping scope" in str(exc_info.value.detail)
    finally:
        session.close()


def test_trigger_solver_run_rejects_global_run_when_scoped_run_is_active():
    session = _build_session()
    try:
        session.add(models.Department(department_id="CPE", department_code="CPE", department_name="Computer Engineering"))
        session.commit()

        trigger_solver_run(
            academic_year=2025,
            semester=1,
            department_id="CPE",
            solver_type="lp",
            time_limit_seconds=600,
            force=False,
            background_tasks=BackgroundTasks(),
            db=session,
        )

        with pytest.raises(HTTPException) as exc_info:
            trigger_solver_run(
                academic_year=2025,
                semester=1,
                department_id=None,
                solver_type="lp",
                time_limit_seconds=600,
                force=False,
                background_tasks=BackgroundTasks(),
                db=session,
            )

        assert exc_info.value.status_code == 409
        assert "CPE" in str(exc_info.value.detail)
    finally:
        session.close()


def test_trigger_solver_run_rejects_scoped_run_when_global_run_is_active():
    session = _build_session()
    try:
        session.add(models.Department(department_id="CPE", department_code="CPE", department_name="Computer Engineering"))
        session.commit()

        trigger_solver_run(
            academic_year=2025,
            semester=1,
            department_id=None,
            solver_type="lp",
            time_limit_seconds=600,
            force=False,
            background_tasks=BackgroundTasks(),
            db=session,
        )

        with pytest.raises(HTTPException) as exc_info:
            trigger_solver_run(
                academic_year=2025,
                semester=1,
                department_id="CPE",
                solver_type="lp",
                time_limit_seconds=600,
                force=False,
                background_tasks=BackgroundTasks(),
                db=session,
            )

        assert exc_info.value.status_code == 409
        assert "all departments" in str(exc_info.value.detail)
    finally:
        session.close()


def test_list_solver_runs_serializes_grouped_department_scope():
    session = _build_session()
    try:
        session.add_all([
            models.Department(department_id="CPE", department_code="CPE", department_name="Computer Engineering"),
            models.Department(department_id="ECE", department_code="ECE", department_name="Electronics Engineering"),
        ])
        session.add(
            models.SolverRun(
                academic_year=2025,
                semester=1,
                department_id=None,
                department_scope_json='["CPE", "ECE"]',
                solver_type="lp",
                status="completed",
            )
        )
        session.commit()

        runs = list_solver_runs(db=session)

        assert len(runs) == 1
        assert runs[0].department_id is None
        assert runs[0].department_ids == ["CPE", "ECE"]
    finally:
        session.close()


def test_serialize_solver_run_includes_single_department_scope():
    session = _build_session()
    try:
        session.add(models.Department(department_id="CPE", department_code="CPE", department_name="Computer Engineering"))
        session.commit()

        run = models.SolverRun(
            academic_year=2025,
            semester=1,
            department_id="CPE",
            solver_type="lp",
            status="completed",
        )
        session.add(run)
        session.commit()
        session.refresh(run)

        serialized = _serialize_solver_run(run)

        assert serialized.department_id == "CPE"
        assert serialized.department_ids == ["CPE"]
    finally:
        session.close()


def test_list_solver_runs_keeps_stored_totals_after_rule_is_disabled():
    session = _build_session()
    try:
        department = models.Department(department_id="CPE", department_code="CPE", department_name="Computer Engineering")
        course = models.Course(
            course_code="CPE101",
            course_name="Intro to CPE",
            year_level=1,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
        )
        room = models.Room(room_code="R101", room_name="Room 101", capacity=40, is_lab=False)
        timeslot = models.Timeslot(
            day_of_week="Monday",
            start_time=time(8, 0),
            end_time=time(9, 30),
            duration_hours=1.5,
        )
        session.add_all([department, course, room, timeslot])
        session.flush()

        offering = models.CourseOffering(
            course_id=course.course_id,
            professor_id=None,
            is_professor_locked=False,
            department_id=department.department_id,
            academic_year=2025,
            semester=1,
            section_id="A",
        )
        session.add(offering)
        session.flush()

        rule = models.ViolationRule(
            rule_code="SC1",
            rule_name="Test Soft Constraint",
            constraint_type="soft",
            enabled=True,
            penalty_points=25,
        )
        run = models.SolverRun(
            academic_year=2025,
            semester=1,
            department_id=department.department_id,
            solver_type="lp",
            status="completed",
            total_violations=1,
            total_penalty_points=25,
        )
        session.add_all([rule, run])
        session.flush()

        schedule = models.GeneratedSchedule(
            offering_id=offering.offering_id,
            room_id=room.room_id,
            day_of_week="Monday",
            start_time=time(8, 0),
            end_time=time(9, 30),
            timeslot_id=timeslot.timeslot_id,
            meeting_type="lecture",
            meeting_pattern="single",
            meeting_instance=1,
            schedule_source="automated",
            solver_run_id=run.solver_run_id,
        )
        session.add(schedule)
        session.flush()

        session.add(
            models.ScheduleViolation(
                schedule_id=schedule.schedule_id,
                rule_id=rule.rule_id,
                violation_details="Recorded while rule was active",
            )
        )
        session.commit()

        rule.enabled = False
        session.commit()

        runs = list_solver_runs(db=session)

        assert len(runs) == 1
        assert runs[0].total_violations == 1
        assert runs[0].total_penalty_points == 25
    finally:
        session.close()


def test_run_violations_view_keeps_historical_entries_after_rule_is_disabled():
    session = _build_session()
    try:
        department = models.Department(department_id="CPE", department_code="CPE", department_name="Computer Engineering")
        course = models.Course(
            course_code="CPE101",
            course_name="Intro to CPE",
            year_level=1,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
        )
        room = models.Room(room_code="R101", room_name="Room 101", capacity=40, is_lab=False)
        timeslot = models.Timeslot(
            day_of_week="Monday",
            start_time=time(8, 0),
            end_time=time(9, 30),
            duration_hours=1.5,
        )
        session.add_all([department, course, room, timeslot])
        session.flush()

        offering = models.CourseOffering(
            course_id=course.course_id,
            professor_id=None,
            is_professor_locked=False,
            department_id=department.department_id,
            academic_year=2025,
            semester=1,
            section_id="A",
        )
        session.add(offering)
        session.flush()

        rule = models.ViolationRule(
            rule_code="SC1",
            rule_name="Test Soft Constraint",
            constraint_type="soft",
            enabled=True,
            penalty_points=25,
        )
        run = models.SolverRun(
            academic_year=2025,
            semester=1,
            department_id=department.department_id,
            solver_type="lp",
            status="completed",
            total_violations=1,
            total_penalty_points=25,
        )
        session.add_all([rule, run])
        session.flush()

        schedule = models.GeneratedSchedule(
            offering_id=offering.offering_id,
            room_id=room.room_id,
            day_of_week="Monday",
            start_time=time(8, 0),
            end_time=time(9, 30),
            timeslot_id=timeslot.timeslot_id,
            meeting_type="lecture",
            meeting_pattern="single",
            meeting_instance=1,
            schedule_source="automated",
            solver_run_id=run.solver_run_id,
        )
        session.add(schedule)
        session.flush()

        session.add(
            models.ScheduleViolation(
                schedule_id=schedule.schedule_id,
                rule_id=rule.rule_id,
                violation_details="Recorded while rule was active",
            )
        )
        session.commit()

        rule.enabled = False
        session.commit()

        response = get_solver_run_violations(run.solver_run_id, db=session)

        assert response["total_violations"] == 1
        assert response["overall_total_penalty_points"] == 25
        assert len(response["violations"]) == 1
        assert response["violations"][0]["rule_code"] == "SC1"
        assert response["summary"][0]["count"] == 1
    finally:
        session.close()
