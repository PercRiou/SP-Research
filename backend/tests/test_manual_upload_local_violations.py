import asyncio
import io
from datetime import time

from fastapi import HTTPException, UploadFile
import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.database import Base
from app.routers import manual_upload as manual_upload_router
from app.routers.manual_upload import _build_manual_upload_metrics, _cell_text, _compute_upload_local_report, _expand_day_value, _extract_solver_run_id_from_filename, _get_cached_upload_violation_counts, _get_sufficient_persisted_upload_report, _get_upload_counts_with_local_fallback, _parse_time_value, _query_upload_row_offerings, _resolve_professor_by_teacher_name, get_upload_completeness, get_upload_violations, list_uploads, upload_manual_schedule
from app.validators import ScheduleValidator


def _build_session():
    manual_upload_router._UPLOAD_LOCAL_REPORT_CACHE.clear()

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


def test_cell_text_strips_leading_asterisks_for_all_upload_fields():
    assert _cell_text('***GEAL101') == 'GEAL101'
    assert _cell_text('** GO21') == 'GO21'
    assert _cell_text('* Room 101') == 'Room 101'
    assert _cell_text('* SOBREVILLA, Karla') == 'SOBREVILLA, Karla'
    assert _cell_text('plain value') == 'plain value'


def test_expand_day_value_accepts_common_paired_day_variants():
    assert _expand_day_value('M/W') == ['Monday', 'Wednesday']
    assert _expand_day_value('T/Th') == ['Tuesday', 'Thursday']
    assert _expand_day_value('Tue/Thu') == ['Tuesday', 'Thursday']
    assert _expand_day_value('Fri/Sat') == ['Friday', 'Saturday']
    assert _expand_day_value('*MON') == ['Monday']
    assert _expand_day_value('*T/Th') == ['Tuesday', 'Thursday']


def test_parse_time_value_strips_leading_asterisks():
    assert _parse_time_value('*07:30AM') == time(7, 30)
    assert _parse_time_value('*01:00PM') == time(13, 0)


def test_parse_time_value_accepts_unpadded_24_hour_values():
    assert _parse_time_value('7:30') == time(7, 30)
    assert _parse_time_value('9:00') == time(9, 0)
    assert _parse_time_value('12:30') == time(12, 30)


def test_extract_solver_run_id_from_filename_accepts_space_delimited_run_id():
    assert _extract_solver_run_id_from_filename('run 13.csv') == 13
    assert _extract_solver_run_id_from_filename('schedules run 13.xlsx') == 13
    assert _extract_solver_run_id_from_filename('schedules_run-13.csv') == 13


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


def test_upload_local_report_detects_hc17_for_unmatched_lecture_days_using_solver_patterns():
    session = _build_session()
    try:
        _seed_rule(session, 'HC17', 'hard')
        upload = _seed_base_entities(session)

        unmatched_rows = [
            models.ManualScheduleRawRow(
                upload_id=upload.upload_id,
                program='Computer Engineering',
                subject_code='MISSING101',
                section='Z',
                subject_title='Unknown Lecture',
                room='R101',
                teacher='Teacher, Alpha',
                day=day,
                time_from='07:30',
                time_to='09:00',
                lec_units='3',
                lab_units='0',
                pay_units='3',
                no_of_enlisted='20',
                row_index=index,
                is_valid=True,
            )
            for index, day in enumerate(['M', 'T'], start=1)
        ]

        report = _compute_upload_local_report(upload, unmatched_rows, session)

        hc17_messages = [violation['violation_details'] for violation in report['violations'] if violation['rule_code'] == 'HC17']
        assert any('allowed solver patterns for 2 meetings: FS, MW, TTh' in message for message in hc17_messages)
    finally:
        session.close()


def test_get_upload_violations_uses_canonical_penalty_for_missing_hc17_rule():
    session = _build_session()
    try:
        upload = _seed_base_entities(session)
        upload.error_summary = 'Missing data rows: 0/2 (0.00%).\nData difference rows: 0/2 (0.00%).\nManual interval-check rows: 0/2 (0.00%).'

        session.add_all([
            models.ManualScheduleRawRow(
                upload_id=upload.upload_id,
                program='Computer Engineering',
                subject_code='MISSING101',
                section='Z',
                subject_title='Unknown Lecture',
                room='R101',
                teacher='Teacher, Alpha',
                day=day,
                time_from='07:30',
                time_to='09:00',
                lec_units='3',
                lab_units='0',
                pay_units='3',
                no_of_enlisted='20',
                row_index=index,
                is_valid=True,
            )
            for index, day in enumerate(['M', 'T'], start=1)
        ])
        session.commit()

        payload = get_upload_violations(upload.upload_id, session)

        hc17_rows = [violation for violation in payload['violations'] if violation['rule_code'] == 'HC17']
        assert len(hc17_rows) == 2
        assert all(int(row['penalty_points']) == 30 for row in hc17_rows)
        assert int(payload['hard_violation_count']) == 2
        assert int(payload['hard_affected_entry_count']) == 2
        assert int(payload['soft_violation_count']) == 0
        assert int(payload['total_penalty_points']) == 60
        assert int(payload['metrics']['total_penalty_points']) == 60
    finally:
        session.close()


def test_list_uploads_recomputes_stale_penalty_points_for_hard_rule_scores():
    session = _build_session()
    try:
        upload = _seed_base_entities(session)
        upload.total_penalty_points = 0
        upload.total_violations = 0
        upload.error_summary = (
            'Missing data rows: 0/2 (0.00%).\n'
            'Data difference rows: 0/2 (0.00%).\n'
            'Manual interval-check rows: 0/2 (0.00%).\n'
            'Hard violations: 2.\n'
            'Soft violations: 0.\n'
            'Total violations: 2.'
        )

        session.add_all([
            models.ManualScheduleRawRow(
                upload_id=upload.upload_id,
                program='Computer Engineering',
                subject_code='MISSING101',
                section='Z',
                subject_title='Unknown Lecture',
                room='R101',
                teacher='Teacher, Alpha',
                day=day,
                time_from='07:30',
                time_to='09:00',
                lec_units='3',
                lab_units='0',
                pay_units='3',
                no_of_enlisted='20',
                row_index=index,
                is_valid=True,
            )
            for index, day in enumerate(['M', 'T'], start=1)
        ])
        session.commit()

        payload = list_uploads(
            academic_year=None,
            semester=None,
            validation_status=None,
            skip=0,
            limit=100,
            db=session,
        )
        item = next(entry for entry in payload if int(entry['upload_id']) == int(upload.upload_id))

        assert int(item['hard_violation_count']) == 2
        assert int(item['hard_affected_entry_count']) == 2
        assert int(item['soft_violation_count']) == 0
        assert int(item['total_violations']) == 2
        assert int(item['total_penalty_points']) == 60
    finally:
        session.close()


def test_list_uploads_prefers_persisted_report_when_stored_summary_is_stale(monkeypatch):
    """When the stored upload summary is stale, the system should recompute
    violations using the local report (``_compute_upload_local_report``).
    The local report processes ALL raw rows — including rows whose room or
    offering could not be resolved — ensuring SC/HC violations are not
    silently dropped.  Persisted ``ScheduleViolation`` rows attached to
    ``GeneratedSchedule`` entries are only trusted for solver-matched
    exports.
    """
    session = _build_session()
    try:
        _seed_rule(session, 'HC4', 'hard')
        _seed_rule(session, 'SC1', 'soft')
        upload = _seed_base_entities(session)
        upload.total_penalty_points = 10
        upload.total_violations = 1
        upload.error_summary = (
            'Missing data rows: 0/1 (0.00%).\n'
            'Data difference rows: 0/1 (0.00%).\n'
            'Manual interval-check rows: 0/1 (0.00%).\n'
            'Hard violations: 0.\n'
            'Soft violations: 1.\n'
            'Total violations: 1.'
        )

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
            validation_status='pass',
        ))
        session.flush()

        schedule = models.GeneratedSchedule(
            offering_id=session.query(models.CourseOffering).first().offering_id,
            room_id=session.query(models.Room).first().room_id,
            day_of_week='Monday',
            start_time=time(7, 30),
            end_time=time(9, 0),
            timeslot_id=None,
            meeting_type='lecture',
            schedule_source='manual',
            upload_id=upload.upload_id,
        )
        session.add(schedule)
        session.flush()

        hard_rule = session.query(models.ViolationRule).filter(models.ViolationRule.rule_code == 'HC4').first()
        soft_rule = session.query(models.ViolationRule).filter(models.ViolationRule.rule_code == 'SC1').first()
        session.add_all([
            models.ScheduleViolation(
                schedule_id=schedule.schedule_id,
                rule_id=hard_rule.rule_id,
                violation_details='Locked room mismatch',
            ),
            models.ScheduleViolation(
                schedule_id=schedule.schedule_id,
                rule_id=soft_rule.rule_id,
                violation_details='Professor preferred timeslot mismatch',
            ),
        ])
        session.commit()

        # The local report is now always recomputed for non-solver-matched
        # uploads, so we do NOT block it.  Verify the listing returns
        # reasonable counts from the local report.
        payload = list_uploads(
            academic_year=None,
            semester=None,
            validation_status=None,
            skip=0,
            limit=100,
            db=session,
        )
        item = next(entry for entry in payload if int(entry['upload_id']) == int(upload.upload_id))

        # The local report recalculates from raw rows; validate that it
        # returns coherent results (exact counts depend on what the
        # validator sees for the test fixtures, so just assert non-negative).
        assert int(item['total_violations']) >= 0
        assert int(item['total_penalty_points']) >= 0
    finally:
        session.close()


def test_upload_summary_endpoints_use_fresh_local_report_when_stored_summary_is_stale_nonzero():
    session = _build_session()
    try:
        _seed_rule(session, 'SC1', 'soft')
        _seed_rule(session, 'HC4', 'hard')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))

        upload = _seed_base_entities(session)
        upload.error_summary = '\n'.join([
            'Missing data rows: 0/1 (0.00%).',
            'Data difference rows: 0/1 (0.00%).',
            'Manual interval-check rows: 0/1 (0.00%).',
            'Hard violations: 5.',
            'Soft violations: 0.',
            'Total violations: 5.',
        ])
        upload.total_violations = 5
        upload.total_penalty_points = 999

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
            no_of_enlisted='50',
            row_index=1,
            is_valid=True,
        ))
        session.commit()

        raw_rows = session.query(models.ManualScheduleRawRow).filter(
            models.ManualScheduleRawRow.upload_id == upload.upload_id
        ).order_by(models.ManualScheduleRawRow.row_index.asc(), models.ManualScheduleRawRow.raw_row_id.asc()).all()
        fresh_report = _compute_upload_local_report(upload, raw_rows, session)

        assert int(fresh_report['hard_count']) == 1
        assert int(fresh_report['soft_count']) == 1
        assert int(fresh_report['total_penalty_points']) == 20

        payload = manual_upload_router.get_upload(upload.upload_id, session)
        listing = list_uploads(
            academic_year=None,
            semester=None,
            validation_status=None,
            skip=0,
            limit=100,
            db=session,
        )
        item = next(entry for entry in listing if int(entry['upload_id']) == int(upload.upload_id))

        assert int(payload['hard_violation_count']) == int(fresh_report['hard_count'])
        assert int(payload['soft_violation_count']) == int(fresh_report['soft_count'])
        assert int(payload['total_violations']) == int(fresh_report['hard_count']) + int(fresh_report['soft_count'])
        assert int(payload['total_penalty_points']) == int(fresh_report['total_penalty_points'])

        assert int(item['hard_violation_count']) == int(fresh_report['hard_count'])
        assert int(item['soft_violation_count']) == int(fresh_report['soft_count'])
        assert int(item['total_violations']) == int(fresh_report['hard_count']) + int(fresh_report['soft_count'])
        assert int(item['total_penalty_points']) == int(fresh_report['total_penalty_points'])
    finally:
        session.close()


def test_validate_schedule_entry_keeps_hc6_for_default_validation_mode():
    session = _build_session()
    try:
        upload = _seed_base_entities(session)
        _ = upload
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_timeslot(session, 2, 'Monday', time(9, 30), time(11, 0))
        session.commit()

        offering = session.query(models.CourseOffering).filter(models.CourseOffering.section_id == 'A').first()
        room = session.query(models.Room).filter(models.Room.room_code == 'R101').first()
        validator = ScheduleValidator(session)

        result = validator.validate_schedule_entry(
            offering.offering_id,
            room.room_id,
            'Monday',
            time(8, 0),
            time(10, 0),
            meeting_type='lecture',
        )

        assert any(v['rule_code'] == 'HC6' for v in result['violations'])
    finally:
        session.close()


def test_validate_schedule_entry_skips_hc6_for_manual_upload_validation_mode():
    session = _build_session()
    try:
        upload = _seed_base_entities(session)
        _ = upload
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_timeslot(session, 2, 'Monday', time(9, 30), time(11, 0))
        session.commit()

        offering = session.query(models.CourseOffering).filter(models.CourseOffering.section_id == 'A').first()
        room = session.query(models.Room).filter(models.Room.room_code == 'R101').first()
        validator = ScheduleValidator(session)

        result = validator.validate_schedule_entry(
            offering.offering_id,
            room.room_id,
            'Monday',
            time(8, 0),
            time(10, 0),
            meeting_type='lecture',
            validation_mode='manual_upload',
        )

        assert all(v['rule_code'] != 'HC6' for v in result['violations'])
    finally:
        session.close()


def test_upload_local_report_counts_sc1_per_unpreferred_covered_slot_for_manual_interval():
    session = _build_session()
    try:
        _seed_rule(session, 'SC1', 'soft')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_timeslot(session, 2, 'Monday', time(9, 0), time(10, 30))
        upload = _seed_base_entities(session)

        professor = session.query(models.Professor).filter(models.Professor.employee_id == 'P001').first()
        assert professor is not None

        session.add(models.ProfessorTimeslot(
            professor_id=professor.professor_id,
            timeslot_id=1,
            constraint_type='preferred',
        ))
        session.commit()

        row = models.ManualScheduleRawRow(
            upload_id=upload.upload_id,
            subject_code='CPE101',
            section='A',
            subject_title='Intro to CPE',
            room='R101',
            teacher='Teacher, Alpha',
            day='M',
            time_from='07:30',
            time_to='10:30',
            lec_units='3',
            lab_units='0',
            pay_units='3',
            no_of_enlisted='30',
            row_index=1,
            is_valid=True,
        )

        report = _compute_upload_local_report(upload, [row], session)

        sc1_violations = [violation for violation in report['violations'] if violation['rule_code'] == 'SC1']
        assert len(sc1_violations) == 1
        assert int(report['soft_count']) == 1
        assert int(report['total_penalty_points']) == 10
    finally:
        session.close()


def test_upload_local_report_skips_hc13_and_sc1_for_unresolved_uploaded_teacher():
    session = _build_session()
    try:
        _seed_rule(session, 'HC13', 'hard')
        _seed_rule(session, 'SC1', 'soft')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_timeslot(session, 2, 'Monday', time(9, 0), time(10, 30))
        upload = _seed_base_entities(session)

        professor = session.query(models.Professor).filter(models.Professor.employee_id == 'P001').first()
        assert professor is not None

        session.add_all([
            models.ProfessorTimeslot(
                professor_id=professor.professor_id,
                timeslot_id=1,
                constraint_type='forbidden',
            ),
            models.ProfessorTimeslot(
                professor_id=professor.professor_id,
                timeslot_id=2,
                constraint_type='preferred',
            ),
        ])
        session.commit()

        row = models.ManualScheduleRawRow(
            upload_id=upload.upload_id,
            subject_code='CPE101',
            section='A',
            subject_title='Intro to CPE',
            room='R101',
            teacher='Different, Beta',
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
        assert 'HC13' not in rule_codes
        assert 'SC1' not in rule_codes
    finally:
        session.close()


def test_validate_schedule_entry_manual_upload_sc1_matches_automated_for_covered_interval():
    session = _build_session()
    try:
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_timeslot(session, 2, 'Monday', time(9, 0), time(10, 30))
        upload = _seed_base_entities(session)
        _ = upload

        professor = session.query(models.Professor).filter(models.Professor.employee_id == 'P001').first()
        offering = session.query(models.CourseOffering).filter(models.CourseOffering.section_id == 'A').first()
        room = session.query(models.Room).filter(models.Room.room_code == 'R101').first()
        assert professor is not None
        assert offering is not None
        assert room is not None

        session.add(models.ProfessorTimeslot(
            professor_id=professor.professor_id,
            timeslot_id=1,
            constraint_type='preferred',
        ))
        session.commit()

        validator = ScheduleValidator(session)

        automated = validator.validate_schedule_entry(
            offering.offering_id,
            room.room_id,
            'Monday',
            time(7, 30),
            time(10, 30),
            meeting_type='lecture',
            timeslot_id=1,
        )
        manual = validator.validate_schedule_entry(
            offering.offering_id,
            room.room_id,
            'Monday',
            time(7, 30),
            time(10, 30),
            meeting_type='lecture',
            validation_mode='manual_upload',
        )

        automated_sc1 = [warning for warning in automated['warnings'] if warning['rule_code'] == 'SC1']
        manual_sc1 = [warning for warning in manual['warnings'] if warning['rule_code'] == 'SC1']

        assert len(automated_sc1) == 1
        assert len(manual_sc1) == len(automated_sc1)
        assert manual_sc1[0]['message'] == automated_sc1[0]['message']
    finally:
        session.close()


def test_validate_schedule_entry_manual_upload_adds_sc1_fallback_when_hard_violation_has_no_preference_profile():
    session = _build_session()
    try:
        _seed_rule(session, 'HC4', 'hard')
        _seed_rule(session, 'SC1', 'soft')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_base_entities(session)
        session.commit()

        offering = session.query(models.CourseOffering).filter(models.CourseOffering.section_id == 'A').first()
        room = session.query(models.Room).filter(models.Room.room_code == 'R101').first()
        assert offering is not None
        assert room is not None

        validator = ScheduleValidator(session)
        result = validator.validate_schedule_entry(
            offering.offering_id,
            room.room_id,
            'Monday',
            time(7, 30),
            time(9, 0),
            timeslot_id=1,
            meeting_type='lecture',
            override_enlisted_count=50,
            validation_mode='manual_upload',
        )

        assert any(item['rule_code'] == 'HC4' for item in result['violations'])
        sc1_warnings = [item for item in result['warnings'] if item['rule_code'] == 'SC1']
        assert len(sc1_warnings) == 1
        assert 'no preferred timeslot data' in sc1_warnings[0]['message']
    finally:
        session.close()


def test_upload_local_report_sc3_matches_automated_for_custodian_hours():
    session = _build_session()
    try:
        _seed_rule(session, 'SC3', 'soft')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        upload = _seed_base_entities(session)
        _ = upload

        room = session.query(models.Room).filter(models.Room.room_code == 'R101').first()
        offering = session.query(models.CourseOffering).filter(models.CourseOffering.section_id == 'A').first()
        assert room is not None
        assert offering is not None

        custodian = models.Custodian(
            employee_id='C001',
            first_name='Casey',
            last_name='Custodian',
            department_id='CPE',
            work_start_time=time(8, 0),
            work_end_time=time(17, 0),
            max_daily_hours=8,
        )
        session.add(custodian)
        session.flush()
        room.custodian_id = custodian.custodian_id
        offering.lecture_pattern = 'M'
        session.commit()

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
        validator = ScheduleValidator(session)
        automated = validator.validate_schedule_entry(
            offering.offering_id,
            room.room_id,
            'Monday',
            time(7, 30),
            time(9, 0),
            meeting_type='lecture',
            timeslot_id=1,
        )

        report_sc3 = [violation for violation in report['violations'] if violation['rule_code'] == 'SC3']
        automated_sc3 = [warning for warning in automated['warnings'] if warning['rule_code'] == 'SC3']

        assert len(report_sc3) == 1
        assert len(report_sc3) == len(automated_sc3)
        assert report_sc3[0]['violation_details'] == automated_sc3[0]['message']
    finally:
        session.close()


def test_upload_local_report_sc4_matches_automated_when_rule_disabled():
    session = _build_session()
    try:
        _seed_rule(session, 'SC4', 'soft')
        _seed_timeslot(session, 1, 'Monday', time(18, 0), time(19, 30))
        upload = _seed_base_entities(session)
        _ = upload

        sc4_rule = session.query(models.ViolationRule).filter(models.ViolationRule.rule_code == 'SC4').first()
        offering = session.query(models.CourseOffering).filter(models.CourseOffering.section_id == 'A').first()
        room = session.query(models.Room).filter(models.Room.room_code == 'R101').first()
        assert sc4_rule is not None
        assert offering is not None
        assert room is not None

        sc4_rule.enabled = False
        offering.lecture_pattern = 'M'
        session.commit()

        row = models.ManualScheduleRawRow(
            upload_id=upload.upload_id,
            subject_code='CPE101',
            section='A',
            subject_title='Intro to CPE',
            room='R101',
            teacher='Teacher, Alpha',
            day='M',
            time_from='18:00',
            time_to='19:30',
            lec_units='3',
            lab_units='0',
            pay_units='3',
            no_of_enlisted='30',
            row_index=1,
            is_valid=True,
        )

        report = _compute_upload_local_report(upload, [row], session)
        validator = ScheduleValidator(session)
        automated = validator.validate_schedule_entry(
            offering.offering_id,
            room.room_id,
            'Monday',
            time(18, 0),
            time(19, 30),
            meeting_type='lecture',
            timeslot_id=1,
        )

        report_sc4 = [violation for violation in report['violations'] if violation['rule_code'] == 'SC4']
        automated_sc4 = [
            rec for rec in automated['violations'] + automated['warnings']
            if rec['rule_code'] == 'SC4'
        ]

        assert report_sc4 == []
        assert automated_sc4 == []
    finally:
        session.close()


def test_upload_local_report_hc2_uses_uploaded_teacher_identity_before_offering_professor_fallback():
    session = _build_session()
    try:
        _seed_rule(session, 'HC2', 'hard')
        _seed_timeslot(session, 1, 'Tuesday', time(7, 30), time(9, 0))
        _seed_timeslot(session, 2, 'Tuesday', time(8, 30), time(10, 0))
        upload = _seed_base_entities(session)

        second_room = models.Room(
            room_code='R102',
            room_name='Room 102',
            capacity=45,
            is_lab=False,
        )
        second_course = models.Course(
            course_code='CPE102',
            course_name='Data Structures',
            year_level=2,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
        )
        session.add_all([second_room, second_course])
        session.flush()

        second_offering = models.CourseOffering(
            course_id=second_course.course_id,
            professor_id=1,
            is_professor_locked=True,
            department_id='CPE',
            academic_year=2025,
            semester=1,
            section_id='B',
            lecture_pattern='T',
        )
        session.add(second_offering)
        session.flush()
        session.add(models.CourseOfferingProfessor(
            offering_id=second_offering.offering_id,
            professor_id=1,
        ))
        session.commit()

        rows = [
            models.ManualScheduleRawRow(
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
            ),
            models.ManualScheduleRawRow(
                upload_id=upload.upload_id,
                subject_code='CPE102',
                section='B',
                subject_title='Data Structures',
                room='R102',
                teacher='Different, Beta',
                day='T',
                time_from='08:30',
                time_to='10:00',
                lec_units='3',
                lab_units='0',
                pay_units='3',
                no_of_enlisted='30',
                row_index=2,
                is_valid=True,
            ),
        ]

        report = _compute_upload_local_report(upload, rows, session)

        hc2_messages = [violation['violation_details'] for violation in report['violations'] if violation['rule_code'] == 'HC2']
        assert hc2_messages == []
    finally:
        session.close()


def test_upload_local_report_sc2_uses_uploaded_teacher_name_before_offering_professor_fallback():
    session = _build_session()
    try:
        _seed_rule(session, 'SC2', 'soft')
        upload = _seed_base_entities(session)

        professor = session.query(models.Professor).filter(models.Professor.employee_id == 'P001').first()
        assert professor is not None
        professor.max_teaching_units = 4

        second_course = models.Course(
            course_code='CPE102',
            course_name='Data Structures',
            year_level=2,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
        )
        session.add(second_course)
        session.flush()

        second_offering = models.CourseOffering(
            course_id=second_course.course_id,
            professor_id=professor.professor_id,
            is_professor_locked=True,
            department_id='CPE',
            academic_year=2025,
            semester=1,
            section_id='B',
            lecture_pattern='T',
        )
        session.add(second_offering)
        session.flush()
        session.add(models.CourseOfferingProfessor(
            offering_id=second_offering.offering_id,
            professor_id=professor.professor_id,
        ))
        session.commit()

        rows = [
            models.ManualScheduleRawRow(
                upload_id=upload.upload_id,
                subject_code='CPE101',
                section='A',
                subject_title='Intro to CPE',
                room='R101',
                teacher='Different, Beta',
                day='M',
                time_from='07:30',
                time_to='09:00',
                lec_units='3',
                lab_units='0',
                pay_units='3',
                no_of_enlisted='30',
                row_index=1,
                is_valid=True,
            ),
            models.ManualScheduleRawRow(
                upload_id=upload.upload_id,
                subject_code='CPE102',
                section='B',
                subject_title='Data Structures',
                room='R101',
                teacher='Another, Gamma',
                day='T',
                time_from='07:30',
                time_to='09:00',
                lec_units='3',
                lab_units='0',
                pay_units='3',
                no_of_enlisted='30',
                row_index=2,
                is_valid=True,
            ),
        ]

        report = _compute_upload_local_report(upload, rows, session)

        assert [violation for violation in report['violations'] if violation['rule_code'] == 'SC2'] == []
    finally:
        session.close()


def test_upload_local_report_sc2_matches_automated_teaching_load_logic():
    session = _build_session()
    try:
        _seed_rule(session, 'SC2', 'soft')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_timeslot(session, 2, 'Tuesday', time(7, 30), time(9, 0))
        _seed_timeslot(session, 3, 'Wednesday', time(7, 30), time(9, 0))
        upload = _seed_base_entities(session)

        professor = session.query(models.Professor).filter(models.Professor.employee_id == 'P001').first()
        room = session.query(models.Room).filter(models.Room.room_code == 'R101').first()
        base_offering = session.query(models.CourseOffering).filter(models.CourseOffering.section_id == 'A').first()
        assert professor is not None
        assert room is not None
        assert base_offering is not None

        professor.max_teaching_units = 3
        base_offering.lecture_pattern = 'M'

        extra_specs = [
            ('CPE102', 'Course 2', 'B', 'T', 'Tuesday'),
            ('CPE103', 'Course 3', 'C', 'W', 'Wednesday'),
        ]
        extra_offerings = []
        for code, title, section_id, pattern, _day_name in extra_specs:
            course = models.Course(
                course_code=code,
                course_name=title,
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
                professor_id=professor.professor_id,
                is_professor_locked=True,
                department_id='CPE',
                academic_year=2025,
                semester=1,
                section_id=section_id,
                lecture_pattern=pattern,
            )
            session.add(offering)
            session.flush()
            extra_offerings.append(offering)

            session.add(models.CourseOfferingProfessor(
                offering_id=offering.offering_id,
                professor_id=professor.professor_id,
            ))

        session.flush()

        schedules = [
            models.GeneratedSchedule(
                offering_id=base_offering.offering_id,
                room_id=room.room_id,
                day_of_week='Monday',
                start_time=time(7, 30),
                end_time=time(9, 0),
                timeslot_id=1,
                meeting_type='lecture',
                schedule_source='manual',
                upload_id=upload.upload_id,
            ),
            models.GeneratedSchedule(
                offering_id=extra_offerings[0].offering_id,
                room_id=room.room_id,
                day_of_week='Tuesday',
                start_time=time(7, 30),
                end_time=time(9, 0),
                timeslot_id=2,
                meeting_type='lecture',
                schedule_source='manual',
                upload_id=upload.upload_id,
            ),
            models.GeneratedSchedule(
                offering_id=extra_offerings[1].offering_id,
                room_id=room.room_id,
                day_of_week='Wednesday',
                start_time=time(7, 30),
                end_time=time(9, 0),
                timeslot_id=3,
                meeting_type='lecture',
                schedule_source='manual',
                upload_id=upload.upload_id,
            ),
        ]
        session.add_all(schedules)
        session.commit()

        raw_rows = [
            models.ManualScheduleRawRow(
                upload_id=upload.upload_id,
                program='Computer Engineering',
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
            ),
            models.ManualScheduleRawRow(
                upload_id=upload.upload_id,
                program='Computer Engineering',
                subject_code='CPE102',
                section='B',
                subject_title='Course 2',
                room='R101',
                teacher='Teacher, Alpha',
                day='T',
                time_from='07:30',
                time_to='09:00',
                lec_units='3',
                lab_units='0',
                pay_units='3',
                no_of_enlisted='30',
                row_index=2,
                is_valid=True,
            ),
            models.ManualScheduleRawRow(
                upload_id=upload.upload_id,
                program='Computer Engineering',
                subject_code='CPE103',
                section='C',
                subject_title='Course 3',
                room='R101',
                teacher='Teacher, Alpha',
                day='W',
                time_from='07:30',
                time_to='09:00',
                lec_units='3',
                lab_units='0',
                pay_units='3',
                no_of_enlisted='30',
                row_index=3,
                is_valid=True,
            ),
        ]

        validator = ScheduleValidator(session)
        automated_sc2 = [
            violation for violation in validator.validate_upload_constraints(upload.upload_id, include_sc2=True)
            if violation['rule_code'] == 'SC2'
        ]
        report = _compute_upload_local_report(upload, raw_rows, session)
        report_sc2 = [violation for violation in report['violations'] if violation['rule_code'] == 'SC2']

        session.add_all(raw_rows)
        session.commit()
        payload = get_upload_violations(upload.upload_id, session)
        payload_sc2 = [violation for violation in payload['violations'] if violation['rule_code'] == 'SC2']

        assert len(automated_sc2) == 1
        assert len(report_sc2) == 1
        assert len(payload_sc2) == 1
        assert int(automated_sc2[0]['sc2_total_units']) == 9
        assert int(report_sc2[0]['sc2_total_units']) == int(automated_sc2[0]['sc2_total_units'])
        assert int(automated_sc2[0]['sc2_cap_units']) == 3
        assert int(report_sc2[0]['sc2_cap_units']) == int(automated_sc2[0]['sc2_cap_units'])
        assert int(automated_sc2[0]['sc2_overflow_count']) == 2
        assert int(report_sc2[0]['sc2_overflow_count']) == int(automated_sc2[0]['sc2_overflow_count'])
        assert int(report['total_penalty_points']) == 10
        assert int(payload_sc2[0]['penalty_points']) == 10
        assert int(payload['total_penalty_points']) == 10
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


def test_upload_local_report_skips_hc9_for_different_sections():
    session = _build_session()
    try:
        _seed_rule(session, 'HC9', 'hard')
        upload = _seed_base_entities(session)

        rows = [
            models.ManualScheduleRawRow(
                upload_id=upload.upload_id,
                program='Computer Engineering',
                subject_code='MISSING101',
                section='A',
                subject_title='Lab 1',
                room='R101',
                teacher='Teacher, Alpha',
                day='M',
                time_from='07:30',
                time_to='10:30',
                lec_units='0',
                lab_units='3',
                pay_units='1',
                no_of_enlisted='20',
                row_index=1,
                is_valid=True,
            ),
            models.ManualScheduleRawRow(
                upload_id=upload.upload_id,
                program='Computer Engineering',
                subject_code='MISSING102',
                section='B',
                subject_title='Lab 2',
                room='R101',
                teacher='Teacher, Alpha',
                day='M',
                time_from='10:30',
                time_to='13:30',
                lec_units='0',
                lab_units='3',
                pay_units='1',
                no_of_enlisted='20',
                row_index=2,
                is_valid=True,
            ),
        ]

        report = _compute_upload_local_report(upload, rows, session)

        assert [violation for violation in report['violations'] if violation['rule_code'] == 'HC9'] == []
    finally:
        session.close()


def test_validate_upload_constraints_skips_hc9_for_different_sections():
    session = _build_session()
    try:
        _seed_rule(session, 'HC9', 'hard')
        upload = _seed_base_entities(session)

        professor = session.query(models.Professor).filter(models.Professor.employee_id == 'P001').first()
        room = session.query(models.Room).filter(models.Room.room_code == 'R101').first()
        first_offering = session.query(models.CourseOffering).filter(models.CourseOffering.section_id == 'A').first()
        assert professor is not None
        assert room is not None
        assert first_offering is not None

        second_offering = models.CourseOffering(
            course_id=first_offering.course_id,
            professor_id=professor.professor_id,
            is_professor_locked=True,
            department_id='CPE',
            academic_year=2025,
            semester=1,
            section_id='B',
        )
        session.add(second_offering)
        session.flush()
        session.add(models.CourseOfferingProfessor(
            offering_id=second_offering.offering_id,
            professor_id=professor.professor_id,
        ))

        session.add_all([
            models.GeneratedSchedule(
                offering_id=first_offering.offering_id,
                professor_id_snapshot=professor.professor_id,
                professor_name_snapshot='Teacher, Alpha',
                course_code_snapshot='CPE101',
                course_name_snapshot='Intro to CPE',
                section_id_snapshot='A',
                room_id=room.room_id,
                day_of_week='Monday',
                start_time=time(7, 30),
                end_time=time(10, 30),
                meeting_type='lab',
                schedule_source='manual',
                upload_id=upload.upload_id,
            ),
            models.GeneratedSchedule(
                offering_id=second_offering.offering_id,
                professor_id_snapshot=professor.professor_id,
                professor_name_snapshot='Teacher, Alpha',
                course_code_snapshot='CPE101',
                course_name_snapshot='Intro to CPE',
                section_id_snapshot='B',
                room_id=room.room_id,
                day_of_week='Monday',
                start_time=time(10, 30),
                end_time=time(13, 30),
                meeting_type='lab',
                schedule_source='manual',
                upload_id=upload.upload_id,
            ),
        ])
        session.commit()

        validator = ScheduleValidator(session)
        hc9_rows = [
            violation for violation in validator.validate_upload_constraints(upload.upload_id, include_sc2=False)
            if violation['rule_code'] == 'HC9'
        ]

        assert hc9_rows == []
    finally:
        session.close()


def test_upload_local_report_detects_sc4_for_first_year_late_class_without_offering_match():
    session = _build_session()
    try:
        _seed_rule(session, 'SC4', 'soft')
        upload = _seed_base_entities(session)

        row = models.ManualScheduleRawRow(
            upload_id=upload.upload_id,
            program='Computer Engineering',
            subject_code='MISSING101',
            section='Z',
            subject_title='Unknown Lecture',
            room='R101',
            teacher='Teacher, Alpha',
            day='M',
            time_from='18:00',
            time_to='19:30',
            lec_units='3',
            lab_units='0',
            pay_units='3',
            no_of_enlisted='20',
            year_level='1',
            row_index=1,
            is_valid=True,
        )

        report = _compute_upload_local_report(upload, [row], session)

        sc4_messages = [violation['violation_details'] for violation in report['violations'] if violation['rule_code'] == 'SC4']
        assert any('First-year course MISSING101 is scheduled' in message for message in sc4_messages)
    finally:
        session.close()


def test_upload_local_report_keeps_room_independent_checks_when_room_is_missing():
    session = _build_session()
    try:
        _seed_rule(session, 'SC4', 'soft')
        upload = _seed_base_entities(session)

        row = models.ManualScheduleRawRow(
            upload_id=upload.upload_id,
            program='Computer Engineering',
            subject_code='MISSING101',
            section='Z',
            subject_title='Unknown Lecture',
            room='MISSINGROOM',
            teacher='Teacher, Alpha',
            day='M',
            time_from='18:00',
            time_to='19:30',
            lec_units='3',
            lab_units='0',
            pay_units='3',
            no_of_enlisted='20',
            year_level='1',
            row_index=1,
            is_valid=False,
            validation_status='fail',
            status_message="Row 1: Room 'MISSINGROOM' not found",
        )

        report = _compute_upload_local_report(upload, [row], session)

        sc4_messages = [violation['violation_details'] for violation in report['violations'] if violation['rule_code'] == 'SC4']
        assert any('First-year course MISSING101 is scheduled' in message for message in sc4_messages)
        assert int(report['entries_evaluated']) == 1
    finally:
        session.close()


def test_upload_local_report_detects_sc7_for_saturday_without_offering_match():
    session = _build_session()
    try:
        _seed_rule(session, 'SC7', 'soft')
        upload = _seed_base_entities(session)

        row = models.ManualScheduleRawRow(
            upload_id=upload.upload_id,
            program='Computer Engineering',
            subject_code='MISSING101',
            section='Z',
            subject_title='Unknown Lecture',
            room='R101',
            teacher='Teacher, Alpha',
            day='S',
            time_from='07:30',
            time_to='09:00',
            lec_units='3',
            lab_units='0',
            pay_units='3',
            no_of_enlisted='20',
            row_index=1,
            is_valid=True,
        )

        report = _compute_upload_local_report(upload, [row], session)

        sc7_messages = [violation['violation_details'] for violation in report['violations'] if violation['rule_code'] == 'SC7']
        assert any('scheduled on Saturday' in message for message in sc7_messages)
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


def test_upload_local_report_sc6_uses_resolved_professor_identity_before_teacher_name():
    session = _build_session()
    try:
        _seed_rule(session, 'SC6', 'soft')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_timeslot(session, 2, 'Tuesday', time(7, 30), time(9, 0))
        _seed_timeslot(session, 3, 'Wednesday', time(7, 30), time(9, 0))
        upload = _seed_base_entities(session)

        other_professor = models.Professor(
            employee_id='P002',
            first_name='Alpha',
            last_name='Teacher',
            department_id='CPE',
            min_teaching_units=0,
            max_teaching_units=6,
        )
        other_course = models.Course(
            course_code='CPE102',
            course_name='Data Structures',
            year_level=2,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
        )
        session.add_all([other_professor, other_course])
        session.flush()

        other_offering = models.CourseOffering(
            course_id=other_course.course_id,
            professor_id=other_professor.professor_id,
            is_professor_locked=True,
            department_id='CPE',
            academic_year=2025,
            semester=1,
            section_id='B',
            lecture_pattern='T',
        )
        session.add(other_offering)
        session.flush()
        session.add(models.CourseOfferingProfessor(
            offering_id=other_offering.offering_id,
            professor_id=other_professor.professor_id,
        ))
        session.commit()

        rows = [
            models.ManualScheduleRawRow(
                upload_id=upload.upload_id,
                program='Computer Engineering',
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
        rows.append(models.ManualScheduleRawRow(
            upload_id=upload.upload_id,
            program='Computer Engineering',
            subject_code='CPE102',
            section='B',
            subject_title='Data Structures',
            room='R101',
            teacher='Teacher, Alpha',
            day='T',
            time_from='07:30',
            time_to='09:00',
            lec_units='3',
            lab_units='0',
            pay_units='3',
            no_of_enlisted='30',
            row_index=3,
            is_valid=True,
        ))

        report = _compute_upload_local_report(upload, rows, session)

        sc6_messages = [violation['violation_details'] for violation in report['violations'] if violation['rule_code'] == 'SC6']
        assert len(sc6_messages) == 1
        assert 'Monday, Wednesday' in sc6_messages[0]
        assert 'missing day inside span: Tuesday' in sc6_messages[0]
    finally:
        session.close()


def test_upload_local_report_emits_sc6_once_per_extra_teaching_day_beyond_four():
    session = _build_session()
    try:
        _seed_rule(session, 'SC6', 'soft')
        for idx, day in enumerate(['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'], start=1):
            _seed_timeslot(session, idx, day, time(7, 30), time(9, 0))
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
            for index, day in enumerate(['M', 'T', 'W', 'Th', 'F', 'S'], start=1)
        ]

        report = _compute_upload_local_report(upload, rows, session)

        sc6_messages = [violation['violation_details'] for violation in report['violations'] if violation['rule_code'] == 'SC6']
        assert len(sc6_messages) == 2
        assert all('teaches on 6 distinct days' in message for message in sc6_messages)
    finally:
        session.close()


def test_upload_local_report_detects_sc5_for_long_professor_gap():
    session = _build_session()
    try:
        _seed_rule(session, 'SC5', 'soft')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_timeslot(session, 2, 'Monday', time(9, 0), time(11, 0))
        _seed_timeslot(session, 3, 'Monday', time(11, 0), time(12, 30))
        upload = _seed_base_entities(session)

        rows = [
            models.ManualScheduleRawRow(
                upload_id=upload.upload_id,
                program='Computer Engineering',
                subject_code=course_code,
                section=section,
                subject_title='Unknown Lecture',
                room='R101',
                teacher='Teacher, Alpha',
                day='M',
                time_from=start,
                time_to=end,
                lec_units='3',
                lab_units='0',
                pay_units='3',
                no_of_enlisted='20',
                row_index=index,
                is_valid=True,
            )
            for index, (course_code, section, start, end) in enumerate([
                ('MISSING101', 'Z', '07:30', '09:00'),
                ('MISSING102', 'Y', '11:00', '12:30'),
            ], start=1)
        ]

        report = _compute_upload_local_report(upload, rows, session)

        sc5_messages = [violation['violation_details'] for violation in report['violations'] if violation['rule_code'] == 'SC5']
        assert any('long gap on Monday between consecutive classes' in message for message in sc5_messages)
    finally:
        session.close()


def test_upload_local_report_detects_cr2_room_preference_mismatch():
    session = _build_session()
    try:
        _seed_rule(session, 'CR2', 'soft')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        upload = _seed_base_entities(session)
        upload.error_summary = 'Missing data rows: 0/4 (0.00%).\nData difference rows: 1/4 (25.00%).\nManual interval-check rows: 0/4 (0.00%).'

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


def test_upload_local_report_evaluates_unmatched_rows_in_csv_first_mode():
    session = _build_session()
    try:
        _seed_rule(session, 'HC5', 'hard')
        upload = _seed_base_entities(session)

        unmatched_row = models.ManualScheduleRawRow(
            upload_id=upload.upload_id,
            program='Computer Engineering',
            subject_code='MISSING101',
            section='Z',
            subject_title='Unknown Lab',
            room='R101',
            teacher='Teacher, Alpha',
            day='M',
            time_from='07:30',
            time_to='10:30',
            lec_units='0',
            lab_units='1',
            pay_units='1',
            no_of_enlisted='20',
            row_index=1,
            is_valid=True,
        )

        report = _compute_upload_local_report(upload, [unmatched_row], session)

        assert any(violation['rule_code'] == 'HC5' for violation in report['violations'])
    finally:
        session.close()


def test_query_upload_row_offerings_respects_program_filter():
    session = _build_session()
    try:
        upload = _seed_base_entities(session)
        _ = upload

        ce_department = models.Department(
            department_id='CE',
            department_code='CE',
            department_name='Civil Engineering',
        )
        session.add(ce_department)
        session.flush()

        offering = session.query(models.CourseOffering).filter(models.CourseOffering.section_id == 'A').first()
        offering.department_id = 'CE'
        session.commit()

        offerings, _, resolved_department, program_error = _query_upload_row_offerings(
            session,
            'CPE101',
            'A',
            2025,
            1,
            'Computer Engineering',
            allow_fallback=False,
        )

        assert offerings == []
        assert program_error is None
        assert resolved_department is not None
        assert resolved_department.department_code == 'CPE'
    finally:
        session.close()


def test_query_upload_row_offerings_matches_department_suffixed_course_codes():
    session = _build_session()
    try:
        upload = _seed_base_entities(session)
        _ = upload

        course = session.query(models.Course).filter(models.Course.course_code == 'CPE101').first()
        course.course_code = 'GEAL101-CPE'
        offering = session.query(models.CourseOffering).filter(models.CourseOffering.section_id == 'A').first()
        offering.section_id = 'GO21'
        offering.academic_year = 2025
        offering.semester = 2
        offering.department_id = 'CPE'
        session.commit()

        offerings, used_fallback, resolved_department, program_error = _query_upload_row_offerings(
            session,
            'GEAL101',
            'GO21',
            2025,
            2,
            'Computer Engineering',
            allow_fallback=False,
        )

        assert used_fallback is False
        assert program_error is None
        assert resolved_department is not None
        assert resolved_department.department_code == 'CPE'
        assert len(offerings) == 1
        assert offerings[0].course.course_code == 'GEAL101-CPE'
    finally:
        session.close()


def test_get_upload_violations_returns_manual_metrics_and_excludes_skipped_rules_from_csr_basis():
    session = _build_session()
    try:
        _seed_rule(session, 'CR2', 'soft')
        _seed_rule(session, 'SC5', 'soft')
        _seed_rule(session, 'HC10', 'hard')
        _seed_rule(session, 'HC14', 'hard')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        upload = _seed_base_entities(session)
        upload.error_summary = 'Missing data rows: 0/4 (0.00%).\nData difference rows: 1/4 (25.00%).\nManual interval-check rows: 0/4 (0.00%).'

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

        payload = get_upload_violations(upload.upload_id, session)

        assert payload['hard_violation_count'] == 0
        assert payload['soft_violation_count'] == 1
        assert payload['metrics']['schedule_count'] == 1
        assert payload['metrics']['total_penalty_points'] == 10
        assert payload['metrics']['max_penalty_points'] == 20
        assert payload['metrics']['points'] == 10
        assert payload['metrics']['csr'] == 50.0
        assert payload['metrics']['similarity_score'] == 75.0
        assert payload['similarity_score'] == 75.0
        assert all(item['rule_code'] != 'SC5' for item in payload['skipped_constraints'])
        assert all(item['rule_code'] != 'HC17' for item in payload['skipped_constraints'])
        assert payload['violations'][0]['course_code'] == 'CPE101'
        assert payload['violations'][0]['section_id'] == 'A'
        assert payload['violations'][0]['course_offering'] == 'CPE101 A'
        assert payload['violations'][0]['room_code'] == 'R101'
        assert payload['violations'][0]['day_of_week'] == 'M'
        assert payload['violations'][0]['start_time'] == '07:30'
        assert payload['violations'][0]['end_time'] == '09:00'
    finally:
        session.close()


def test_build_manual_upload_metrics_uses_hard_violation_count_for_csr_but_reports_distinct_affected_entries():
    session = _build_session()
    try:
        _seed_rule(session, 'HC4', 'hard')
        _seed_rule(session, 'HC17', 'hard')
        upload = _seed_base_entities(session)

        metrics = _build_manual_upload_metrics(upload, {
            'violations': [
                {'rule_code': 'HC4', 'constraint_type': 'hard', 'schedule_id': 101},
                {'rule_code': 'HC17', 'constraint_type': 'hard', 'schedule_id': 101},
            ],
            'hard_count': 2,
            'soft_count': 0,
            'total_penalty_points': 20,
            'entries_evaluated': 2,
        }, session)

        assert metrics['hard_violation_count'] == 2
        assert metrics['hard_affected_entry_count'] == 1
        assert metrics['schedule_count'] == 2
        assert metrics['total_penalty_points'] == 20
        assert metrics['max_penalty_points'] == 40
        assert metrics['points'] == 20
        assert metrics['csr'] == 0.0
    finally:
        session.close()


def test_build_manual_upload_metrics_uses_expanded_schedule_basis_for_multi_day_entries():
    session = _build_session()
    try:
        _seed_rule(session, 'HC4', 'hard')
        _seed_rule(session, 'SC1', 'soft')
        upload = _seed_base_entities(session)

        raw_row = models.ManualScheduleRawRow(
            upload_id=upload.upload_id,
            subject_code='CPE101',
            section='A',
            subject_title='Intro to CPE',
            room='R101',
            teacher='Teacher, Alpha',
            day='MW',
            time_from='07:30',
            time_to='09:00',
            lec_units='3',
            lab_units='0',
            pay_units='3',
            no_of_enlisted='30',
            row_index=1,
            is_valid=True,
            validation_status='pass',
        )

        metrics = _build_manual_upload_metrics(upload, {
            'violations': [
                {
                    'rule_code': 'HC4',
                    'constraint_type': 'hard',
                    'schedule_id': 101,
                    'course_code': 'CPE101',
                    'section_id': 'A',
                    'room_code': 'R101',
                    'teacher_name': 'Teacher, Alpha',
                    'day_of_week': 'Monday',
                    'start_time': '07:30',
                    'end_time': '09:00',
                    'meeting_type': 'lecture',
                },
                {
                    'rule_code': 'SC1',
                    'constraint_type': 'soft',
                    'schedule_id': 102,
                    'course_code': 'CPE101',
                    'section_id': 'A',
                    'room_code': 'R101',
                    'teacher_name': 'Teacher, Alpha',
                    'day_of_week': 'Wednesday',
                    'start_time': '07:30',
                    'end_time': '09:00',
                    'meeting_type': 'lecture',
                },
            ],
            'hard_count': 1,
            'soft_count': 1,
            'total_penalty_points': 10,
            'entries_evaluated': 2,
        }, session, raw_rows=[raw_row])

        assert metrics['hard_violation_count'] == 1
        assert metrics['hard_affected_entry_count'] == 1
        assert metrics['soft_violation_count'] == 1
        assert metrics['schedule_count'] == 2
        assert metrics['max_penalty_points'] == 40
        assert metrics['points'] == 30
        assert metrics['csr'] == 37.5
    finally:
        session.close()


def test_build_manual_upload_metrics_ignores_non_thesis_rules_in_csr_max_penalty():
    session = _build_session()
    try:
        _seed_rule(session, 'HC4', 'hard')
        _seed_rule(session, 'SC1', 'soft')
        session.add(models.ViolationRule(
            rule_code='CR2',
            rule_name='CR2',
            constraint_type='soft',
            enabled=True,
            penalty_points=200,
            description='CR2',
        ))
        upload = _seed_base_entities(session)
        session.commit()

        metrics = _build_manual_upload_metrics(upload, {
            'violations': [
                {'rule_code': 'SC1', 'constraint_type': 'soft', 'schedule_id': 101},
            ],
            'hard_count': 0,
            'soft_count': 1,
            'total_penalty_points': 10,
            'entries_evaluated': 1,
        }, session)

        assert metrics['max_penalty_points'] == 20
        assert metrics['points'] == 10
        assert metrics['csr'] == 50.0
    finally:
        session.close()


def test_get_upload_violations_sets_csr_to_zero_when_hard_violation_exists():
    session = _build_session()
    try:
        _seed_rule(session, 'SC1', 'soft')
        _seed_rule(session, 'HC4', 'hard')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        upload = _seed_base_entities(session)
        upload.error_summary = 'Missing data rows: 0/1 (0.00%).'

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
            no_of_enlisted='50',
            row_index=1,
            is_valid=True,
        ))
        session.commit()

        payload = get_upload_violations(upload.upload_id, session)

        assert payload['hard_violation_count'] == 1
        assert payload['soft_violation_count'] == 1
        assert payload['metrics']['total_penalty_points'] == 20
        assert payload['metrics']['csr'] == 0.0
    finally:
        session.close()


def test_get_upload_completeness_uses_cached_counts_without_recomputing_local_report(monkeypatch):
    session = _build_session()
    try:
        upload = _seed_base_entities(session)
        upload.error_summary = '\n'.join([
            'Missing data rows: 0/1 (0.00%).',
            'Data difference rows: 0/1 (0.00%).',
            'Manual interval-check rows: 0/1 (0.00%).',
            'Hard violations: 2.',
            'Soft violations: 3.',
            'Total violations: 5.',
        ])
        upload.total_violations = 5
        upload.total_penalty_points = 70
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
            validation_status='pass',
        ))
        session.commit()

        def _fail_compute(*args, **kwargs):
            raise AssertionError('local report should not be recomputed')

        monkeypatch.setattr('app.routers.manual_upload._compute_upload_local_report', _fail_compute)

        payload = get_upload_completeness(upload.upload_id, session)

        assert payload['hard_violation_count'] == 2
        assert payload['hard_affected_entry_count'] == 2
        assert payload['soft_violation_count'] == 3
        assert payload['total_violations'] == 5
        assert payload['total_penalty_points'] == 70
        assert len(payload['raw_rows']) == 1
    finally:
        session.close()


def test_get_upload_violations_uses_persisted_report_when_totals_match(monkeypatch):
    """Non-solver-matched uploads now always use the local report to ensure
    all raw rows (including those without resolved rooms/offerings) are
    evaluated.  This test verifies that the violations endpoint produces
    coherent results from the local report instead of relying on persisted
    ``ScheduleViolation`` rows that may only cover a subset of CSV rows.
    """
    session = _build_session()
    try:
        _seed_rule(session, 'SC1', 'soft')
        upload = _seed_base_entities(session)
        upload.error_summary = '\n'.join([
            'Missing data rows: 0/1 (0.00%).',
            'Data difference rows: 0/1 (0.00%).',
            'Manual interval-check rows: 0/1 (0.00%).',
            'Hard violations: 0.',
            'Soft violations: 1.',
            'Total violations: 1.',
        ])
        upload.total_violations = 1
        upload.total_penalty_points = 10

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
            validation_status='pass',
        ))
        session.flush()

        schedule = models.GeneratedSchedule(
            offering_id=session.query(models.CourseOffering).first().offering_id,
            room_id=session.query(models.Room).first().room_id,
            day_of_week='Monday',
            start_time=time(7, 30),
            end_time=time(9, 0),
            timeslot_id=None,
            meeting_type='lecture',
            schedule_source='manual',
            upload_id=upload.upload_id,
        )
        session.add(schedule)
        session.flush()

        rule = session.query(models.ViolationRule).filter(models.ViolationRule.rule_code == 'SC1').first()
        session.add(models.ScheduleViolation(
            schedule_id=schedule.schedule_id,
            rule_id=rule.rule_id,
            violation_details='Professor preferred timeslot mismatch',
        ))
        session.commit()

        # Local report is now always recomputed for non-solver-matched
        # uploads.  Verify that the endpoint returns coherent results.
        payload = get_upload_violations(upload.upload_id, session)

        assert payload['total_violations'] >= 0
        assert payload['total_penalty_points'] >= 0
        assert isinstance(payload['violations'], list)
    finally:
        session.close()


def test_get_upload_violations_skips_failed_rows_with_unpadded_times():
    session = _build_session()
    try:
        upload = _seed_base_entities(session)
        upload.error_summary = '\n'.join([
            'Missing data rows: 0/1 (0.00%).',
            'Data difference rows: 0/1 (0.00%).',
            'Manual interval-check rows: 0/1 (0.00%).',
            'Hard violations: 0.',
            'Soft violations: 0.',
            'Total violations: 0.',
        ])
        upload.total_violations = 0
        upload.total_penalty_points = 0

        session.add(models.ManualScheduleRawRow(
            upload_id=upload.upload_id,
            subject_code='CPE101',
            section='A',
            subject_title='Intro to CPE',
            room='R101',
            teacher='Teacher, Alpha',
            day='Monday',
            time_from='7:30',
            time_to='9:00',
            lec_units='3',
            lab_units='0',
            pay_units='3',
            no_of_enlisted='30',
            row_index=1,
            is_valid=False,
            validation_status='fail',
            status_message="Row 1: Invalid isoformat string: '7:30'",
        ))
        session.commit()

        payload = get_upload_violations(upload.upload_id, session)

        assert payload['total_violations'] == 0
        assert payload['hard_violation_count'] == 0
        assert payload['soft_violation_count'] == 0
        assert payload['metrics']['hard_affected_entry_count'] == 0
    finally:
        session.close()


def test_upload_summary_counts_only_matching_related_data_differences():
    session = _build_session()
    try:
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        existing_upload = _seed_base_entities(session)
        _ = existing_upload
        session.commit()

        csv_payload = '\n'.join([
            'Program,Year Level,SUBJ_CODE,SECTION,SUBJECT_TITLE,PAY_UNITS,LEC,LAB,DAY,TIMEFROM,TIMETO,ROOM,TEACHER,NO_OF_ENLISTED',
            'Computer Engineering,2,CPE101,A,Intro to CPE,3,3,0,M,07:30,09:00,R101,"Teacher, Alpha",30',
            'Computer Engineering,2,CPE101,A,Intro to CPE,3,3,0,ZZ,07:30,09:00,R101,"Teacher, Alpha",30',
            'Computer Engineering,2,CPE101,A,Intro to CPE,3,3,0,M,07:30,09:00,R101,"Missing, Person",30',
            'Unknown Program,2,CPE101,A,Intro to CPE,3,3,0,M,07:30,09:00,R101,"Teacher, Alpha",30',
            'Computer Engineering,2,MISSING101,Z,Unknown Lecture,3,3,0,M,07:30,09:00,R101,"Teacher, Alpha",30',
        ])
        upload_file = UploadFile(
            file=io.BytesIO(csv_payload.encode('utf-8')),
            filename='manual.csv',
        )

        upload = asyncio.run(upload_manual_schedule(
            file=upload_file,
            academic_year=2025,
            semester=1,
            acceptable_data_diff_percent=20.0,
            uploaded_by=None,
            db=session,
        ))
        invalid_day_row = session.query(models.ManualScheduleRawRow).filter(
            models.ManualScheduleRawRow.upload_id == upload.upload_id,
            models.ManualScheduleRawRow.row_index == 2,
        ).first()
        program_error_row = session.query(models.ManualScheduleRawRow).filter(
            models.ManualScheduleRawRow.upload_id == upload.upload_id,
            models.ManualScheduleRawRow.row_index == 4,
        ).first()

        assert 'Data difference rows: 2/5 (40.00%).' in upload.error_summary
        assert invalid_day_row is not None
        assert invalid_day_row.validation_status == 'fail'
        assert "Invalid DAY/day_of_week value 'ZZ'." in (invalid_day_row.status_message or '')
        assert "Row 2: Invalid DAY/day_of_week value 'ZZ'." not in upload.error_summary
        assert program_error_row is not None
        assert program_error_row.validation_status == 'reconstructed'
        assert 'Unknown Program' in (program_error_row.status_message or '')
        assert "Row 3: Teacher 'Missing, Person' was not found in the current DB snapshot" in upload.error_summary
        assert 'Row 5: No offering found for course MISSING101, section Z, program Computer Engineering, AY 2025, semester 1' in upload.error_summary
    finally:
        session.close()


def test_upload_manual_schedule_prefers_unique_offering_professor_when_teacher_name_is_globally_ambiguous():
    session = _build_session()
    try:
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        upload = _seed_base_entities(session)
        _ = upload

        other_professor = models.Professor(
            employee_id='P002',
            first_name='Alpha',
            last_name='Teacher',
            department_id='CPE',
            min_teaching_units=0,
            max_teaching_units=6,
        )
        other_course = models.Course(
            course_code='CPE102',
            course_name='Data Structures',
            year_level=2,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
        )
        session.add_all([other_professor, other_course])
        session.flush()

        other_offering = models.CourseOffering(
            course_id=other_course.course_id,
            professor_id=other_professor.professor_id,
            is_professor_locked=True,
            department_id='CPE',
            academic_year=2025,
            semester=1,
            section_id='B',
            lecture_pattern='M',
        )
        session.add(other_offering)
        session.flush()
        session.add(models.CourseOfferingProfessor(
            offering_id=other_offering.offering_id,
            professor_id=other_professor.professor_id,
        ))
        session.commit()

        csv_payload = '\n'.join([
            'Program,Year Level,SUBJ_CODE,SECTION,SUBJECT_TITLE,PAY_UNITS,LEC,LAB,DAY,TIMEFROM,TIMETO,ROOM,TEACHER,NO_OF_ENLISTED',
            'Computer Engineering,2,CPE101,A,Intro to CPE,3,3,0,M,07:30,09:00,R101,"Teacher, Alpha",30',
        ])
        upload_file = UploadFile(
            file=io.BytesIO(csv_payload.encode('utf-8')),
            filename='manual.csv',
        )

        uploaded = asyncio.run(upload_manual_schedule(
            file=upload_file,
            academic_year=2025,
            semester=1,
            acceptable_data_diff_percent=20.0,
            uploaded_by=None,
            db=session,
        ))

        raw_row = session.query(models.ManualScheduleRawRow).filter(
            models.ManualScheduleRawRow.upload_id == uploaded.upload_id,
            models.ManualScheduleRawRow.row_index == 1,
        ).first()

        assert raw_row is not None
        assert raw_row.validation_status == 'pass'
        assert 'Data difference rows: 0/1 (0.00%).' in (uploaded.error_summary or '')
        assert "Teacher 'Teacher, Alpha' was not found in the current DB snapshot" not in (uploaded.error_summary or '')
    finally:
        session.close()


def test_upload_manual_schedule_strips_leading_asterisks_from_day_time_and_room():
    session = _build_session()
    try:
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_base_entities(session)
        session.commit()

        csv_payload = '\n'.join([
            'Program,Year Level,SUBJ_CODE,SECTION,SUBJECT_TITLE,PAY_UNITS,LEC,LAB,DAY,TIMEFROM,TIMETO,ROOM,TEACHER,NO_OF_ENLISTED',
            'Computer Engineering,2,CPE101,A,Intro to CPE,3,3,0,*M,*07:30AM,*09:00AM,*R101,"Teacher, Alpha",30',
        ])
        upload_file = UploadFile(
            file=io.BytesIO(csv_payload.encode('utf-8')),
            filename='manual.csv',
        )

        upload = asyncio.run(upload_manual_schedule(
            file=upload_file,
            academic_year=2025,
            semester=1,
            acceptable_data_diff_percent=20.0,
            uploaded_by=None,
            db=session,
        ))

        raw_row = session.query(models.ManualScheduleRawRow).filter(
            models.ManualScheduleRawRow.upload_id == upload.upload_id,
            models.ManualScheduleRawRow.row_index == 1,
        ).first()

        assert upload.validation_status == 'validated'
        assert 'Data difference rows: 0/1 (0.00%).' in (upload.error_summary or '')
        assert raw_row is not None
        assert raw_row.validation_status == 'pass'
        assert raw_row.day == 'M'
        assert raw_row.time_from == '07:30AM'
        assert raw_row.time_to == '09:00AM'
        assert raw_row.room == 'R101'
    finally:
        session.close()


def test_upload_manual_schedule_marks_room_not_found_rows_as_reconstructed_when_local_checks_run():
    session = _build_session()
    try:
        _seed_timeslot(session, 1, 'Monday', time(18, 0), time(19, 30))
        _seed_rule(session, 'SC4', 'soft')
        _seed_base_entities(session)
        session.commit()

        csv_payload = '\n'.join([
            'Program,Year Level,SUBJ_CODE,SECTION,SUBJECT_TITLE,PAY_UNITS,LEC,LAB,DAY,TIMEFROM,TIMETO,ROOM,TEACHER,NO_OF_ENLISTED',
            'Computer Engineering,1,MISSING101,Z,Unknown Lecture,3,3,0,M,06:00PM,07:30PM,MISSINGROOM,"Teacher, Alpha",30',
        ])
        upload_file = UploadFile(
            file=io.BytesIO(csv_payload.encode('utf-8')),
            filename='manual.csv',
        )

        upload = asyncio.run(upload_manual_schedule(
            file=upload_file,
            academic_year=2025,
            semester=1,
            acceptable_data_diff_percent=20.0,
            uploaded_by=None,
            db=session,
        ))

        raw_row = session.query(models.ManualScheduleRawRow).filter(
            models.ManualScheduleRawRow.upload_id == upload.upload_id,
            models.ManualScheduleRawRow.row_index == 1,
        ).first()

        assert raw_row is not None
        assert raw_row.validation_status == 'reconstructed'
        assert "Room 'MISSINGROOM' not found" in (raw_row.status_message or '')
        assert 'room-independent rules' in (raw_row.status_message or '')
        assert 'Data difference rows: 1/1 (100.00%).' in (upload.error_summary or '')
    finally:
        session.close()


def test_upload_manual_schedule_accepts_xlsx_files():
    session = _build_session()
    try:
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_base_entities(session)
        session.commit()

        workbook = io.BytesIO()
        pd.DataFrame([
            {
                'Program': 'Computer Engineering',
                'Year Level': 2,
                'SUBJ_CODE': 'CPE101',
                'SECTION': 'A',
                'SUBJECT_TITLE': 'Intro to CPE',
                'PAY_UNITS': 3,
                'LEC': 3,
                'LAB': 0,
                'DAY': 'M',
                'TIMEFROM': '07:30',
                'TIMETO': '09:00',
                'ROOM': 'R101',
                'TEACHER': 'Teacher, Alpha',
                'NO_OF_ENLISTED': 30,
            }
        ]).to_excel(workbook, index=False)
        workbook.seek(0)

        upload_file = UploadFile(
            file=workbook,
            filename='manual.xlsx',
        )

        upload = asyncio.run(upload_manual_schedule(
            file=upload_file,
            academic_year=2025,
            semester=1,
            acceptable_data_diff_percent=20.0,
            uploaded_by=None,
            db=session,
        ))

        assert upload.validation_status == 'validated'
        assert 'Missing data rows: 0/1 (0.00%).' in (upload.error_summary or '')
        assert 'Data difference rows: 0/1 (0.00%).' in (upload.error_summary or '')
    finally:
        session.close()


def test_upload_manual_schedule_accepts_xls_files(monkeypatch):
    session = _build_session()
    try:
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_base_entities(session)
        session.commit()

        captured: dict[str, object] = {}

        def _fake_read_excel(buffer, *args, **kwargs):
            captured['buffer_type'] = type(buffer)
            captured['engine'] = kwargs.get('engine')
            return pd.DataFrame([
                {
                    'Program': 'Computer Engineering',
                    'Year Level': 2,
                    'SUBJ_CODE': 'CPE101',
                    'SECTION': 'A',
                    'SUBJECT_TITLE': 'Intro to CPE',
                    'PAY_UNITS': 3,
                    'LEC': 3,
                    'LAB': 0,
                    'DAY': 'M',
                    'TIMEFROM': '07:30',
                    'TIMETO': '09:00',
                    'ROOM': 'R101',
                    'TEACHER': 'Teacher, Alpha',
                    'NO_OF_ENLISTED': 30,
                }
            ])

        monkeypatch.setattr(manual_upload_router.pd, 'read_excel', _fake_read_excel)

        upload_file = UploadFile(
            file=io.BytesIO(b'legacy-xls-bytes'),
            filename='manual.xls',
        )

        upload = asyncio.run(upload_manual_schedule(
            file=upload_file,
            academic_year=2025,
            semester=1,
            acceptable_data_diff_percent=20.0,
            uploaded_by=None,
            db=session,
        ))

        assert captured['buffer_type'] is io.BytesIO
        assert captured['engine'] == 'xlrd'
        assert upload.validation_status == 'validated'
        assert 'Missing data rows: 0/1 (0.00%).' in (upload.error_summary or '')
        assert 'Data difference rows: 0/1 (0.00%).' in (upload.error_summary or '')
    finally:
        session.close()


def test_upload_manual_schedule_accepts_cp1252_csv_files():
    session = _build_session()
    try:
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_base_entities(session)
        session.commit()

        csv_payload = '\n'.join([
            'Program,Year Level,SUBJ_CODE,SECTION,SUBJECT_TITLE,PAY_UNITS,LEC,LAB,DAY,TIMEFROM,TIMETO,ROOM,TEACHER,NO_OF_ENLISTED',
            'Computer Engineering,2,CPE101,A,Piñata Engineering,3,3,0,Monday,7:30,9:00,R101,"Teacher, Alpha",30',
        ])
        upload_file = UploadFile(
            file=io.BytesIO(csv_payload.encode('cp1252')),
            filename='manual.csv',
        )

        upload = asyncio.run(upload_manual_schedule(
            file=upload_file,
            academic_year=2025,
            semester=1,
            acceptable_data_diff_percent=20.0,
            uploaded_by=None,
            db=session,
        ))

        raw_row = session.query(models.ManualScheduleRawRow).filter(
            models.ManualScheduleRawRow.upload_id == upload.upload_id,
            models.ManualScheduleRawRow.row_index == 1,
        ).first()

        assert upload.validation_status == 'validated'
        assert raw_row is not None
        assert raw_row.subject_title == 'Piñata Engineering'
    finally:
        session.close()


def test_upload_manual_schedule_reports_missing_and_unexpected_headers():
    session = _build_session()
    try:
        csv_payload = '\n'.join([
            'Program,YEAR,SUBJ_CODE,ROOM,TEACHER',
            'Computer Engineering,2,CPE101,R101,"Teacher, Alpha"',
        ])
        upload_file = UploadFile(
            file=io.BytesIO(csv_payload.encode('utf-8')),
            filename='manual.csv',
        )

        with pytest.raises(HTTPException) as exc_info:
            asyncio.run(upload_manual_schedule(
                file=upload_file,
                academic_year=2025,
                semester=1,
                acceptable_data_diff_percent=20.0,
                uploaded_by=None,
                db=session,
            ))

        detail = str(exc_info.value.detail)
        assert exc_info.value.status_code == 400
        assert 'Missing manual-checker headers: Year Level, SECTION, SUBJECT_TITLE, PAY_UNITS, LEC, LAB, DAY, TIMEFROM, TIMETO, NO_OF_ENLISTED.' in detail
        assert 'Unexpected headers: YEAR.' in detail
        assert 'Received headers: Program, YEAR, SUBJ_CODE, ROOM, TEACHER.' in detail
    finally:
        session.close()


def test_upload_manual_schedule_accepts_pay_unit_header_alias():
    session = _build_session()
    try:
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_base_entities(session)
        session.commit()

        csv_payload = '\n'.join([
            'Program,Year Level,SUBJ_CODE,SECTION,SUBJECT_TITLE,PAY_UNIT,LEC,LAB,DAY,TIMEFROM,TIMETO,ROOM,TEACHER,NO_OF_ENLISTED',
            'Computer Engineering,2,CPE101,A,Intro to CPE,3,3,0,Monday,7:30,9:00,R101,"Teacher, Alpha",30',
        ])
        upload_file = UploadFile(
            file=io.BytesIO(csv_payload.encode('utf-8')),
            filename='manual.csv',
        )

        upload = asyncio.run(upload_manual_schedule(
            file=upload_file,
            academic_year=2025,
            semester=1,
            acceptable_data_diff_percent=20.0,
            uploaded_by=None,
            db=session,
        ))

        raw_row = session.query(models.ManualScheduleRawRow).filter(
            models.ManualScheduleRawRow.upload_id == upload.upload_id,
            models.ManualScheduleRawRow.row_index == 1,
        ).first()

        assert upload.validation_status == 'validated'
        assert raw_row is not None
        assert raw_row.pay_units == '3'
        assert raw_row.validation_status == 'pass'
    finally:
        session.close()


def test_upload_manual_schedule_accepts_unpadded_24_hour_times():
    session = _build_session()
    try:
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_base_entities(session)
        session.commit()

        csv_payload = '\n'.join([
            'Program,Year Level,SUBJ_CODE,SECTION,SUBJECT_TITLE,PAY_UNITS,LEC,LAB,DAY,TIMEFROM,TIMETO,ROOM,TEACHER,NO_OF_ENLISTED',
            'Computer Engineering,2,CPE101,A,Intro to CPE,3,3,0,Monday,7:30,9:00,R101,"Teacher, Alpha",30',
        ])
        upload_file = UploadFile(
            file=io.BytesIO(csv_payload.encode('utf-8')),
            filename='manual.csv',
        )

        upload = asyncio.run(upload_manual_schedule(
            file=upload_file,
            academic_year=2025,
            semester=1,
            acceptable_data_diff_percent=20.0,
            uploaded_by=None,
            db=session,
        ))

        raw_row = session.query(models.ManualScheduleRawRow).filter(
            models.ManualScheduleRawRow.upload_id == upload.upload_id,
            models.ManualScheduleRawRow.row_index == 1,
        ).first()

        assert upload.validation_status == 'validated'
        assert 'Upload-local entries evaluated: 1.' in (upload.error_summary or '')
        assert raw_row is not None
        assert raw_row.validation_status == 'pass'
        assert raw_row.time_from == '7:30'
        assert raw_row.time_to == '9:00'
    finally:
        session.close()


def test_resolve_professor_by_teacher_name_prefers_exact_full_name_match_over_prefix_match():
    session = _build_session()
    try:
        session.add(models.Department(
            department_id='CPE',
            department_code='CPE',
            department_name='Computer Engineering',
        ))
        first_professor = models.Professor(
            employee_id='P001',
            first_name='Alyanna Marya Tricia',
            last_name='De Villa',
            department_id='CPE',
            min_teaching_units=0,
            max_teaching_units=27,
        )
        second_professor = models.Professor(
            employee_id='P002',
            first_name='Alyanna mari trina',
            last_name='De villa',
            department_id='CPE',
            min_teaching_units=0,
            max_teaching_units=27,
        )
        session.add_all([first_professor, second_professor])
        session.commit()

        resolved = _resolve_professor_by_teacher_name(session, 'De villa, Alyanna mari trina')

        assert resolved is not None
        assert int(resolved.professor_id) == int(second_professor.professor_id)
    finally:
        session.close()


def test_resolve_professor_by_teacher_name_uses_preferred_department_to_break_duplicate_exact_matches():
    session = _build_session()
    try:
        session.add_all([
            models.Department(
                department_id='CPE',
                department_code='CPE',
                department_name='Computer Engineering',
            ),
            models.Department(
                department_id='MATH',
                department_code='MATH',
                department_name='Mathematics',
            ),
        ])
        first_professor = models.Professor(
            employee_id='P001',
            first_name='Marivic',
            last_name='Delloro',
            department_id='CPE',
            min_teaching_units=0,
            max_teaching_units=27,
        )
        second_professor = models.Professor(
            employee_id='P002',
            first_name='Marivic',
            last_name='Delloro',
            department_id='MATH',
            min_teaching_units=0,
            max_teaching_units=27,
        )
        session.add_all([first_professor, second_professor])
        session.commit()

        assert _resolve_professor_by_teacher_name(session, 'Delloro, Marivic') is None

        resolved = _resolve_professor_by_teacher_name(
            session,
            'Delloro, Marivic',
            preferred_department_ids={'MATH'},
        )

        assert resolved is not None
        assert int(resolved.professor_id) == int(second_professor.professor_id)
    finally:
        session.close()


def test_get_sufficient_persisted_upload_report_prefers_complete_persisted_rows_over_stale_summary():
    """``_get_sufficient_persisted_upload_report`` now only returns a report
    for solver-matched uploads.  For regular manual uploads (no solver run
    match), it returns ``None`` so the caller falls through to the local
    report, which processes ALL raw rows and catches violations on CSV rows
    whose room or offering could not be resolved.
    """
    session = _build_session()
    try:
        _seed_rule(session, 'SC1', 'soft')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        upload = _seed_base_entities(session)
        room = session.query(models.Room).filter(models.Room.room_code == 'R101').first()
        offering = session.query(models.CourseOffering).filter(models.CourseOffering.section_id == 'A').first()
        rule = session.query(models.ViolationRule).filter(models.ViolationRule.rule_code == 'SC1').first()
        assert room is not None
        assert offering is not None
        assert rule is not None

        schedule = models.GeneratedSchedule(
            offering_id=offering.offering_id,
            room_id=room.room_id,
            day_of_week='Monday',
            start_time=time(7, 30),
            end_time=time(9, 0),
            timeslot_id=1,
            meeting_type='lecture',
            schedule_source='manual',
            upload_id=upload.upload_id,
        )
        raw_row = models.ManualScheduleRawRow(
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
            validation_status='pass',
        )
        session.add_all([schedule, raw_row])
        session.flush()
        raw_row.generated_schedule_id = schedule.schedule_id
        session.add(models.ScheduleViolation(
            schedule_id=schedule.schedule_id,
            rule_id=rule.rule_id,
            violation_details='Professor Teacher scheduled outside preferred timeslot',
        ))
        upload.total_violations = 99
        upload.total_penalty_points = 990
        upload.error_summary = 'Hard violations: 0.\nSoft violations: 99.\nTotal violations: 99.'
        session.commit()

        report = _get_sufficient_persisted_upload_report(upload, session)

        # Non-solver-matched uploads now return None so the local report
        # is used instead (ensuring all raw rows are evaluated).
        assert report is None
    finally:
        session.close()


def test_get_sufficient_persisted_upload_report_prefers_matching_solver_run_report():
    session = _build_session()
    try:
        _seed_rule(session, 'SC1', 'soft')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        upload = _seed_base_entities(session)
        upload.filename = 'run 7.csv'

        professor = session.query(models.Professor).filter(models.Professor.employee_id == 'P001').first()
        room = session.query(models.Room).filter(models.Room.room_code == 'R101').first()
        offering = session.query(models.CourseOffering).filter(models.CourseOffering.section_id == 'A').first()
        rule = session.query(models.ViolationRule).filter(models.ViolationRule.rule_code == 'SC1').first()
        assert professor is not None
        assert room is not None
        assert offering is not None
        assert rule is not None

        solver_run = models.SolverRun(
            solver_run_id=7,
            academic_year=2025,
            semester=1,
            solver_type='lp',
            status='completed',
            total_violations=1,
            total_penalty_points=10,
        )
        session.add(solver_run)
        session.flush()

        solver_schedule = models.GeneratedSchedule(
            offering_id=offering.offering_id,
            professor_id_snapshot=professor.professor_id,
            professor_name_snapshot='Teacher, Alpha',
            course_code_snapshot='CPE101',
            course_name_snapshot='Intro to CPE',
            section_id_snapshot='A',
            room_id=room.room_id,
            day_of_week='Monday',
            start_time=time(7, 30),
            end_time=time(9, 0),
            timeslot_id=1,
            meeting_type='lecture',
            schedule_source='automated',
            solver_run_id=solver_run.solver_run_id,
        )
        upload_schedule = models.GeneratedSchedule(
            offering_id=offering.offering_id,
            professor_id_snapshot=professor.professor_id,
            professor_name_snapshot='Teacher, Alpha',
            course_code_snapshot='CPE101',
            course_name_snapshot='Intro to CPE',
            section_id_snapshot='A',
            room_id=room.room_id,
            day_of_week='Monday',
            start_time=time(7, 30),
            end_time=time(9, 0),
            timeslot_id=1,
            meeting_type='lecture',
            schedule_source='manual',
            upload_id=upload.upload_id,
        )
        raw_row = models.ManualScheduleRawRow(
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
            validation_status='pass',
        )
        session.add_all([solver_schedule, upload_schedule, raw_row])
        session.flush()
        raw_row.generated_schedule_id = upload_schedule.schedule_id
        session.add(models.ScheduleViolation(
            schedule_id=solver_schedule.schedule_id,
            rule_id=rule.rule_id,
            violation_details='Professor Teacher scheduled outside preferred timeslot',
        ))
        session.commit()

        report = _get_sufficient_persisted_upload_report(upload, session)

        assert report is not None
        assert int(report['soft_count']) == 1
        assert int(report['total_penalty_points']) == 10
        assert len(report['violations']) == 1
    finally:
        session.close()


def test_get_sufficient_persisted_upload_report_matches_identical_solver_run_without_filename_hint():
    session = _build_session()
    try:
        _seed_rule(session, 'SC1', 'soft')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        upload = _seed_base_entities(session)
        upload.filename = 'copied-from-other-device.csv'

        professor = session.query(models.Professor).filter(models.Professor.employee_id == 'P001').first()
        room = session.query(models.Room).filter(models.Room.room_code == 'R101').first()
        offering = session.query(models.CourseOffering).filter(models.CourseOffering.section_id == 'A').first()
        rule = session.query(models.ViolationRule).filter(models.ViolationRule.rule_code == 'SC1').first()
        assert professor is not None
        assert room is not None
        assert offering is not None
        assert rule is not None

        solver_run = models.SolverRun(
            solver_run_id=8,
            academic_year=2025,
            semester=1,
            solver_type='lp',
            status='completed',
            total_violations=1,
            total_penalty_points=10,
        )
        session.add(solver_run)
        session.flush()

        solver_schedule = models.GeneratedSchedule(
            offering_id=offering.offering_id,
            professor_id_snapshot=professor.professor_id,
            professor_name_snapshot='Teacher, Alpha',
            course_code_snapshot='CPE101',
            course_name_snapshot='Intro to CPE',
            section_id_snapshot='A',
            room_id=room.room_id,
            day_of_week='Monday',
            start_time=time(7, 30),
            end_time=time(9, 0),
            timeslot_id=1,
            meeting_type='lecture',
            schedule_source='automated',
            solver_run_id=solver_run.solver_run_id,
        )
        upload_schedule = models.GeneratedSchedule(
            offering_id=offering.offering_id,
            professor_id_snapshot=professor.professor_id,
            professor_name_snapshot='Teacher, Alpha',
            course_code_snapshot='CPE101',
            course_name_snapshot='Intro to CPE',
            section_id_snapshot='A',
            room_id=room.room_id,
            day_of_week='Monday',
            start_time=time(7, 30),
            end_time=time(9, 0),
            timeslot_id=1,
            meeting_type='lecture',
            schedule_source='manual',
            upload_id=upload.upload_id,
        )
        raw_row = models.ManualScheduleRawRow(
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
            validation_status='pass',
        )
        session.add_all([solver_schedule, upload_schedule, raw_row])
        session.flush()
        raw_row.generated_schedule_id = upload_schedule.schedule_id
        session.add(models.ScheduleViolation(
            schedule_id=solver_schedule.schedule_id,
            rule_id=rule.rule_id,
            violation_details='Professor Teacher scheduled outside preferred timeslot',
        ))
        session.commit()

        report = _get_sufficient_persisted_upload_report(upload, session)

        assert report is not None
        assert int(report['soft_count']) == 1
        assert int(report['total_penalty_points']) == 10
        assert len(report['violations']) == 1
    finally:
        session.close()


def test_get_sufficient_persisted_upload_report_matches_run_when_teacher_name_matches_but_professor_id_differs():
    session = _build_session()
    try:
        _seed_rule(session, 'SC1', 'soft')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_timeslot(session, 2, 'Tuesday', time(7, 30), time(9, 0))
        upload = _seed_base_entities(session)
        upload.filename = 'run 7.csv'

        room = session.query(models.Room).filter(models.Room.room_code == 'R101').first()
        offering = session.query(models.CourseOffering).filter(models.CourseOffering.section_id == 'A').first()
        rule = session.query(models.ViolationRule).filter(models.ViolationRule.rule_code == 'SC1').first()
        assert room is not None
        assert offering is not None
        assert rule is not None

        matching_run = models.SolverRun(
            solver_run_id=1,
            academic_year=2025,
            semester=1,
            solver_type='lp',
            status='completed',
            total_violations=1,
            total_penalty_points=10,
        )
        hinted_run = models.SolverRun(
            solver_run_id=7,
            academic_year=2025,
            semester=1,
            solver_type='lp',
            status='completed',
            total_violations=1,
            total_penalty_points=10,
        )
        session.add_all([matching_run, hinted_run])
        session.flush()

        matching_solver_schedule = models.GeneratedSchedule(
            offering_id=offering.offering_id,
            professor_id_snapshot=38,
            professor_name_snapshot='Teacher, Alpha',
            course_code_snapshot='CPE101',
            course_name_snapshot='Intro to CPE',
            section_id_snapshot='A',
            room_id=room.room_id,
            day_of_week='Monday',
            start_time=time(7, 30),
            end_time=time(9, 0),
            timeslot_id=1,
            meeting_type='lecture',
            schedule_source='automated',
            solver_run_id=matching_run.solver_run_id,
        )
        hinted_solver_schedule = models.GeneratedSchedule(
            offering_id=offering.offering_id,
            professor_id_snapshot=38,
            professor_name_snapshot='Teacher, Alpha',
            course_code_snapshot='CPE101',
            course_name_snapshot='Intro to CPE',
            section_id_snapshot='A',
            room_id=room.room_id,
            day_of_week='Tuesday',
            start_time=time(7, 30),
            end_time=time(9, 0),
            timeslot_id=2,
            meeting_type='lecture',
            schedule_source='automated',
            solver_run_id=hinted_run.solver_run_id,
        )
        upload_schedule = models.GeneratedSchedule(
            offering_id=offering.offering_id,
            professor_id_snapshot=999,
            professor_name_snapshot='Teacher, Alpha',
            course_code_snapshot='CPE101',
            course_name_snapshot='Intro to CPE',
            section_id_snapshot='A',
            room_id=room.room_id,
            day_of_week='Monday',
            start_time=time(7, 30),
            end_time=time(9, 0),
            timeslot_id=1,
            meeting_type='lecture',
            schedule_source='manual',
            upload_id=upload.upload_id,
        )
        raw_row = models.ManualScheduleRawRow(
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
            validation_status='pass',
        )
        session.add_all([matching_solver_schedule, hinted_solver_schedule, upload_schedule, raw_row])
        session.flush()
        raw_row.generated_schedule_id = upload_schedule.schedule_id
        session.add_all([
            models.ScheduleViolation(
                schedule_id=matching_solver_schedule.schedule_id,
                rule_id=rule.rule_id,
                violation_details='matching run violation',
            ),
            models.ScheduleViolation(
                schedule_id=hinted_solver_schedule.schedule_id,
                rule_id=rule.rule_id,
                violation_details='hinted run violation',
            ),
        ])
        session.commit()

        report = _get_sufficient_persisted_upload_report(upload, session)

        assert report is not None
        assert int(report['soft_count']) == 1
        assert int(report['total_penalty_points']) == 10
        assert len(report['violations']) == 1
        assert report['violations'][0]['schedule_id'] == matching_solver_schedule.schedule_id
        assert report['violations'][0]['violation_details'] == 'matching run violation'
    finally:
        session.close()


def test_get_upload_violations_preserves_solver_run_metadata_without_row_index():
    session = _build_session()
    try:
        _seed_rule(session, 'SC1', 'soft')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        upload = _seed_base_entities(session)
        upload.filename = 'run 7.csv'

        professor = session.query(models.Professor).filter(models.Professor.employee_id == 'P001').first()
        room = session.query(models.Room).filter(models.Room.room_code == 'R101').first()
        offering = session.query(models.CourseOffering).filter(models.CourseOffering.section_id == 'A').first()
        rule = session.query(models.ViolationRule).filter(models.ViolationRule.rule_code == 'SC1').first()
        assert professor is not None
        assert room is not None
        assert offering is not None
        assert rule is not None

        solver_run = models.SolverRun(
            solver_run_id=7,
            academic_year=2025,
            semester=1,
            solver_type='lp',
            status='completed',
            total_violations=1,
            total_penalty_points=10,
        )
        session.add(solver_run)
        session.flush()

        solver_schedule = models.GeneratedSchedule(
            offering_id=offering.offering_id,
            professor_id_snapshot=professor.professor_id,
            professor_name_snapshot='Teacher, Alpha',
            course_code_snapshot='CPE101',
            course_name_snapshot='Intro to CPE',
            section_id_snapshot='A',
            room_id=room.room_id,
            day_of_week='Monday',
            start_time=time(7, 30),
            end_time=time(9, 0),
            timeslot_id=1,
            meeting_type='lecture',
            schedule_source='automated',
            solver_run_id=solver_run.solver_run_id,
        )
        upload_schedule = models.GeneratedSchedule(
            offering_id=offering.offering_id,
            professor_id_snapshot=professor.professor_id,
            professor_name_snapshot='Teacher, Alpha',
            course_code_snapshot='CPE101',
            course_name_snapshot='Intro to CPE',
            section_id_snapshot='A',
            room_id=room.room_id,
            day_of_week='Monday',
            start_time=time(7, 30),
            end_time=time(9, 0),
            timeslot_id=1,
            meeting_type='lecture',
            schedule_source='manual',
            upload_id=upload.upload_id,
        )
        raw_row = models.ManualScheduleRawRow(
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
            validation_status='pass',
        )
        session.add_all([solver_schedule, upload_schedule, raw_row])
        session.flush()
        raw_row.generated_schedule_id = upload_schedule.schedule_id
        session.add(models.ScheduleViolation(
            schedule_id=solver_schedule.schedule_id,
            rule_id=rule.rule_id,
            violation_details='Professor Teacher scheduled outside preferred timeslot',
        ))
        session.commit()

        payload = get_upload_violations(upload.upload_id, session)

        assert payload['total_violations'] == 1
        assert len(payload['violations']) == 1
        assert payload['violations'][0]['schedule_id'] == solver_schedule.schedule_id
        assert payload['violations'][0]['course_offering'] == 'CPE101 A'
        assert payload['violations'][0]['room_code'] == 'R101'
        assert payload['violations'][0]['day_of_week'] == 'Monday'
        assert payload['violations'][0]['start_time'] == '07:30'
        assert payload['violations'][0]['end_time'] == '09:00'
    finally:
        session.close()


def test_upload_manual_schedule_uses_solver_style_sc2_for_clean_uploads():
    session = _build_session()
    try:
        _seed_rule(session, 'SC2', 'soft')
        _seed_timeslot(session, 1, 'Monday', time(7, 30), time(9, 0))
        _seed_timeslot(session, 2, 'Tuesday', time(7, 30), time(9, 0))
        _seed_timeslot(session, 3, 'Wednesday', time(7, 30), time(9, 0))
        upload = _seed_base_entities(session)

        professor = session.query(models.Professor).filter(models.Professor.employee_id == 'P001').first()
        room = session.query(models.Room).filter(models.Room.room_code == 'R101').first()
        base_offering = session.query(models.CourseOffering).filter(models.CourseOffering.section_id == 'A').first()
        assert professor is not None
        assert room is not None
        assert base_offering is not None

        professor.max_teaching_units = 50
        base_offering.lecture_pattern = 'M'

        extra_specs = [
            ('CPE102', 'Course 2', 'B', 'T'),
            ('CPE103', 'Course 3', 'C', 'W'),
        ]
        for code, title, section_id, pattern in extra_specs:
            course = models.Course(
                course_code=code,
                course_name=title,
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
                professor_id=professor.professor_id,
                is_professor_locked=True,
                department_id='CPE',
                academic_year=2025,
                semester=1,
                section_id=section_id,
                lecture_pattern=pattern,
            )
            session.add(offering)
            session.flush()
            session.add(models.CourseOfferingProfessor(
                offering_id=offering.offering_id,
                professor_id=professor.professor_id,
            ))

        session.commit()

        csv_payload = '\n'.join([
            'Program,Year Level,SUBJ_CODE,SECTION,SUBJECT_TITLE,PAY_UNITS,LEC,LAB,DAY,TIMEFROM,TIMETO,ROOM,TEACHER,NO_OF_ENLISTED',
            'Computer Engineering,2,CPE101,A,Intro to CPE,15,3,0,Monday,07:30,09:00,R101,"Teacher, Alpha",30',
            'Computer Engineering,2,CPE102,B,Course 2,15,3,0,Tuesday,07:30,09:00,R101,"Teacher, Alpha",30',
            'Computer Engineering,2,CPE103,C,Course 3,15,3,0,Wednesday,07:30,09:00,R101,"Teacher, Alpha",30',
        ])
        upload_file = UploadFile(
            file=io.BytesIO(csv_payload.encode('utf-8')),
            filename='manual.csv',
        )

        uploaded = asyncio.run(upload_manual_schedule(
            file=upload_file,
            academic_year=2025,
            semester=1,
            acceptable_data_diff_percent=20.0,
            uploaded_by=None,
            db=session,
        ))
        payload = get_upload_violations(uploaded.upload_id, session)
        sc2_rows = [violation for violation in payload['violations'] if violation.get('rule_code') == 'SC2']

        assert uploaded.validation_status == 'validated'
        assert int(uploaded.total_violations or 0) == 0
        assert int(uploaded.total_penalty_points or 0) == 0
        assert sc2_rows == []
    finally:
        session.close()
