from datetime import time

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.database import Base
from app.routers.manual_upload import _compute_upload_local_report, _get_cached_upload_violation_counts, _get_upload_counts_with_local_fallback


def _build_session():
    seen_index_names: set[str] = set()
    for table in Base.metadata.tables.values():
        for index in table.indexes:
            if not index.name:
                continue
            if index.name in seen_index_names:
                index.name = f'{table.name}_{index.name}'
            seen_index_names.add(index.name)

    engine = create_engine('sqlite:///:memory:')
    TestingSessionLocal = sessionmaker(bind=engine)
    Base.metadata.create_all(bind=engine)
    return TestingSessionLocal()


def _seed_rule(session, code: str, constraint_type: str):
    session.add(models.ViolationRule(
        rule_code=code,
        rule_name=code,
        constraint_type=constraint_type,
        enabled=True,
        penalty_points=10,
        description=code,
    ))


def _seed_timeslot(session, timeslot_id: int, day: str, start: time, end: time):
    duration_minutes = ((end.hour * 60 + end.minute) - (start.hour * 60 + start.minute))
    session.add(models.Timeslot(
        timeslot_id=timeslot_id,
        day_of_week=day,
        start_time=start,
        end_time=end,
        duration_hours=duration_minutes / 60.0,
        is_blocked=False,
    ))


def _seed_base_entities(session):
    department = models.Department(
        department_id='CPE',
        department_code='CPE',
        department_name='Computer Engineering',
    )
    professor = models.Professor(
        employee_id='P001',
        first_name='Alpha',
        last_name='Teacher',
        department_id='CPE',
        min_teaching_units=0,
        max_teaching_units=6,
    )
    room = models.Room(
        room_code='R101',
        room_name='Room 101',
        capacity=45,
        is_lab=False,
    )
    course = models.Course(
        course_code='CPE101',
        course_name='Intro to CPE',
        year_level=2,
        is_lab=False,
        units=3,
        pay_units=3,
        lecture_hours=3,
        lab_hours=0,
    )
    upload = models.ManualScheduleUpload(
        filename='manual.csv',
        academic_year=2025,
        semester=1,
        completeness_score=100.0,
    )
    session.add_all([department, professor, room, course, upload])
    session.flush()

    offering = models.CourseOffering(
        course_id=course.course_id,
        professor_id=professor.professor_id,
        is_professor_locked=True,
        department_id='CPE',
        academic_year=2025,
        semester=1,
        section_id='A',
        lecture_pattern='MW',
    )
    session.add(offering)
    session.flush()
    session.add(models.CourseOfferingProfessor(
        offering_id=offering.offering_id,
        professor_id=professor.professor_id,
    ))
    session.flush()
    return upload


def test_upload_local_report_detects_hc17_for_matched_rows_in_local_mode():
    session = _build_session()
    try:
        _seed_rule(session, 'HC17', 'hard')
        _seed_timeslot(session, 1, 'Tuesday', time(7, 30), time(9, 0))
        upload = _seed_base_entities(session)

        matched_row = models.ManualScheduleRawRow(
            upload_id=upload.upload_id,
            subject_code='CPE101',
            section='A',
            subject_title='Intro to CPE',
            room='R101',
            teacher='Teacher, Alpha',
            day='T',
            time_from='07:30',
            time_to='09:00',
            lec_units='3',
            lab_units='0',
            pay_units='3',
            no_of_enlisted='30',
            row_index=1,
            is_valid=True,
        )
        unresolved_row = models.ManualScheduleRawRow(
            upload_id=upload.upload_id,
            subject_code='MISSING101',
            section='Z',
            subject_title='Unknown',
            room='R101',
            teacher='Teacher, Alpha',
            day='M',
            time_from='07:30',
            time_to='09:00',
            lec_units='3',
            lab_units='0',
            pay_units='3',
            no_of_enlisted='20',
            row_index=2,
            is_valid=True,
        )

        report = _compute_upload_local_report(upload, [matched_row, unresolved_row], session)

        rule_codes = {violation['rule_code'] for violation in report['violations']}
        assert 'HC17' in rule_codes
    finally:
        session.close()


def test_upload_local_report_detects_hc7_consecutive_professor_pattern():
    session = _build_session()
    try:
        _seed_rule(session, 'HC7', 'hard')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_timeslot(session, 2, 'Monday', time(9, 0), time(10, 30))
        _seed_timeslot(session, 3, 'Monday', time(10, 30), time(12, 0))
        upload = _seed_base_entities(session)

        rows = [
            models.ManualScheduleRawRow(
                upload_id=upload.upload_id,
                subject_code='CPE101',
                section='A',
                subject_title='Intro to CPE',
                room='R101',
                teacher='Teacher, Alpha',
                day='M',
                time_from=start,
                time_to=end,
                lec_units='3',
                lab_units='0',
                pay_units='3',
                no_of_enlisted='30',
                row_index=index,
                is_valid=True,
            )
            for index, (start, end) in enumerate([
                ('07:30', '09:00'),
                ('09:00', '10:30'),
                ('10:30', '12:00'),
            ], start=1)
        ]

        report = _compute_upload_local_report(upload, rows, session)

        hc7_count = sum(1 for violation in report['violations'] if violation['rule_code'] == 'HC7')
        assert hc7_count == 3
    finally:
        session.close()


def test_upload_local_report_detects_sc6_non_consecutive_teaching_days():
    session = _build_session()
    try:
        _seed_rule(session, 'SC6', 'soft')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_timeslot(session, 2, 'Wednesday', time(7, 30), time(9, 0))
        upload = _seed_base_entities(session)

        rows = [
            models.ManualScheduleRawRow(
                upload_id=upload.upload_id,
                subject_code='CPE101',
                section='A',
                subject_title='Intro to CPE',
                room='R101',
                teacher='Teacher, Alpha',
                day=day,
                time_from='07:30',
                time_to='09:00',
                lec_units='3',
                lab_units='0',
                pay_units='3',
                no_of_enlisted='30',
                row_index=index,
                is_valid=True,
            )
            for index, day in enumerate(['M', 'W'], start=1)
        ]

        report = _compute_upload_local_report(upload, rows, session)

        sc6_messages = [violation['violation_details'] for violation in report['violations'] if violation['rule_code'] == 'SC6']
        assert any('non-consecutive' in message for message in sc6_messages)
    finally:
        session.close()


def test_upload_local_report_detects_cr2_room_preference_mismatch():
    session = _build_session()
    try:
        _seed_rule(session, 'CR2', 'soft')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        upload = _seed_base_entities(session)

        preferred_room = models.Room(
            room_code='R102',
            room_name='Room 102',
            capacity=45,
            is_lab=False,
        )
        session.add(preferred_room)
        session.flush()

        course = session.query(models.Course).filter(models.Course.course_code == 'CPE101').first()
        session.add(models.CourseRoom(
            course_id=course.course_id,
            room_id=preferred_room.room_id,
            meeting_type='lecture',
            is_preferred=True,
        ))
        session.flush()

        row = models.ManualScheduleRawRow(
            upload_id=upload.upload_id,
            subject_code='CPE101',
            section='A',
            subject_title='Intro to CPE',
            room='R101',
            teacher='Teacher, Alpha',
            day='M',
            time_from='07:30',
            time_to='09:00',
            lec_units='3',
            lab_units='0',
            pay_units='3',
            no_of_enlisted='30',
            row_index=1,
            is_valid=True,
        )

        report = _compute_upload_local_report(upload, [row], session)

        rule_codes = {violation['rule_code'] for violation in report['violations']}
        assert 'CR2' in rule_codes
    finally:
        session.close()


def test_cached_upload_violation_counts_are_parsed_from_summary():
    session = _build_session()
    try:
        upload = models.ManualScheduleUpload(
            filename='manual.csv',
            academic_year=2025,
            semester=1,
            evaluation_mode='full',
            error_summary='Upload-local entries evaluated: 12.\nHard violations: 3.\nSoft violations: 5.\nTotal violations: 8.',
        )

        parsed = _get_cached_upload_violation_counts(upload)

        assert parsed == (3, 5)
    finally:
        session.close()


def test_force_local_report_ignores_cached_counts_when_no_schedules_exist():
    session = _build_session()
    try:
        _seed_rule(session, 'CR2', 'soft')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        upload = _seed_base_entities(session)
        upload.evaluation_mode = 'full'
        upload.error_summary = 'Upload-local entries evaluated: 1.\nHard violations: 0.\nSoft violations: 1.\nTotal violations: 1.'

        preferred_room = models.Room(
            room_code='R102',
            room_name='Room 102',
            capacity=45,
            is_lab=False,
        )
        session.add(preferred_room)
        session.flush()

        course = session.query(models.Course).filter(models.Course.course_code == 'CPE101').first()
        session.add(models.CourseRoom(
            course_id=course.course_id,
            room_id=preferred_room.room_id,
            meeting_type='lecture',
            is_preferred=True,
        ))
        session.add(models.ManualScheduleRawRow(
            upload_id=upload.upload_id,
            subject_code='CPE101',
            section='A',
            subject_title='Intro to CPE',
            room='R101',
            teacher='Teacher, Alpha',
            day='M',
            time_from='07:30',
            time_to='09:00',
            lec_units='3',
            lab_units='0',
            pay_units='3',
            no_of_enlisted='30',
            row_index=1,
            is_valid=True,
        ))
        session.commit()

        hard_count, soft_count, local_report = _get_upload_counts_with_local_fallback(upload, session, force_local_report=True)

        assert (hard_count, soft_count) == (0, 1)
        assert local_report is not None
        assert any(violation['rule_code'] == 'CR2' for violation in local_report['violations'])
    finally:
        session.close()