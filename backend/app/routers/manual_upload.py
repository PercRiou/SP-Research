"""
Manual Schedule Upload and Validation API endpoints
"""
import csv
import io

from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Query, Form, Response
from sqlalchemy.orm import Session, joinedload
from sqlalchemy import func
from typing import List, Optional
try:
    import pandas as pd
except ImportError:
    pd = None
from pathlib import Path
import os
import re
from datetime import time

from app.database import get_db
from app import models, schemas
from app.validators import ScheduleValidator, ViolationScorer
from app.solvers.shared import get_offering_snapshot


def _build_course_id_to_code(db: Session) -> dict[int, str]:
    # Courses are small in this project; a single query keeps the violation humanizer simple.
    mapping: dict[int, str] = {}
    try:
        courses = db.query(models.Course).all()
        for c in courses:
            try:
                cid = int(getattr(c, 'course_id'))
                code = str(getattr(c, 'course_code', '') or '').strip()
                if cid and code:
                    mapping[cid] = code
            except Exception:
                continue
    except Exception:
        return mapping
    return mapping


def _build_room_id_to_display(db: Session) -> dict[int, str]:
    mapping: dict[int, str] = {}
    try:
        rooms = db.query(models.Room).all()
        for r in rooms:
            try:
                rid = int(getattr(r, 'room_id'))
                code = str(getattr(r, 'room_code', '') or '').strip()
                name = str(getattr(r, 'room_name', '') or '').strip()
                if not rid:
                    continue
                if code and name:
                    mapping[rid] = f"{code} ({name})"
                elif code:
                    mapping[rid] = code
                elif name:
                    mapping[rid] = name
            except Exception:
                continue
    except Exception:
        return mapping
    return mapping


def _build_offering_id_to_display(schedules: list[models.GeneratedSchedule]) -> dict[int, str]:
    mapping: dict[int, str] = {}
    for s in schedules:
        try:
            oid = int(getattr(s, 'offering_id'))
        except Exception:
            continue
        if not oid:
            continue

        course_code = str(getattr(s, 'course_code_snapshot', '') or '').strip()
        section_id = str(getattr(s, 'section_id_snapshot', '') or '').strip()
        course_name = str(getattr(s, 'course_name_snapshot', '') or '').strip()

        display = ''
        if course_code and section_id:
            display = f"{course_code} {section_id}"
        elif course_code:
            display = course_code
        elif course_name:
            display = course_name

        if display:
            mapping.setdefault(oid, display)
    return mapping


def _humanize_violation_details(
    raw: object,
    offering_id_to_display: dict[int, str],
    room_id_to_display: dict[int, str],
    course_id_to_code: dict[int, str],
) -> str:
    text = str(raw or '')
    if not text:
        return ''

    # Replace Offering IDs -> offering display.
    def repl_offering(match: re.Match) -> str:
        oid = int(match.group(1))
        display = offering_id_to_display.get(oid)
        return f"Offering {display}" if display else match.group(0)

    text = re.sub(r"\bOffering\s+(\d+)\b", repl_offering, text)

    # Replace Course IDs -> course code.
    def repl_course(match: re.Match) -> str:
        cid = int(match.group(1))
        code = course_id_to_code.get(cid)
        return f"Course {code}" if code else match.group(0)

    text = re.sub(r"\bCourse\s+(\d+)\b", repl_course, text)

    # Replace room_id=123 / room 123 patterns.
    def repl_room_num(match: re.Match) -> str:
        rid = int(match.group(1))
        display = room_id_to_display.get(rid)
        # Keep the original prefix casing (room/Room/room_id=)
        prefix = match.group(0).split(match.group(1))[0]
        return f"{prefix}{display}" if display else match.group(0)

    text = re.sub(r"\broom_id\s*=?\s*(\d+)\b", repl_room_num, text, flags=re.IGNORECASE)
    text = re.sub(r"\broom\s+(\d+)\b", repl_room_num, text, flags=re.IGNORECASE)

    # Replace bracketed room-id lists: [141, 145]
    def repl_room_list(match: re.Match) -> str:
        body = match.group(1)
        try:
            ids = [int(x.strip()) for x in body.split(',') if x.strip().isdigit()]
        except Exception:
            return match.group(0)
        if not ids:
            return match.group(0)
        mapped = [room_id_to_display.get(rid, str(rid)) for rid in ids]
        return f"[{', '.join(mapped)}]"

    text = re.sub(r"\[\s*(\d+(?:\s*,\s*\d+)*)\s*\]", repl_room_list, text)
    return text

router = APIRouter()

UPLOAD_DIRECTORY = os.getenv("UPLOAD_DIRECTORY", "./uploads")
Path(UPLOAD_DIRECTORY).mkdir(exist_ok=True)

LEGACY_REQUIRED_COLUMNS = [
    'course_code', 'professor_id', 'room_code', 'day_of_week',
    'start_time', 'end_time', 'meeting_type'
]

MANUAL_CHECKER_REQUIRED_HEADERS = [
    'SUBJ_CODE', 'SECTION', 'SUBJECT_TITLE',
    'PAY_UNITS', 'LEC', 'LAB', 'DAY', 'TIMEFROM', 'TIMETO',
    'ROOM', 'TEACHER', 'NO_OF_ENLISTED'
]

MANUAL_CHECKER_OPTIONAL_HEADERS = ['Program', 'Year Level']

MANUAL_CHECKER_HEADER_ALIASES = {
    'PROGRAM': 'Program',
    'YEAR_LEVEL': 'Year Level',
    'YEARLEVEL': 'Year Level',
    'SUBJCODE': 'SUBJ_CODE',
    'SECTION': 'SECTION',
    'SUBJECTTITLE': 'SUBJECT_TITLE',
    'UNITS': 'PAY_UNITS',
    'UNIT': 'PAY_UNITS',
    'PAYUNIT': 'PAY_UNITS',
    'PAYUNITS': 'PAY_UNITS',
    'LEC': 'LEC',
    'LAB': 'LAB',
    'DAY': 'DAY',
    'TIMEFROM': 'TIMEFROM',
    'TIMETO': 'TIMETO',
    'ROOM': 'ROOM',
    'TEACHER': 'TEACHER',
    'NOOFENLISTED': 'NO_OF_ENLISTED',
}

MANUAL_UPLOAD_SYNTHETIC_TAG_PREFIX = 'manual_upload_synthetic:'


def _normalize_header_name(value: object) -> str:
    return ''.join(ch for ch in str(value or '').upper() if ch.isalnum())


def _canonicalize_manual_checker_headers(df):
    rename_map = {}
    existing = set(df.columns)
    for col in df.columns:
        normalized = _normalize_header_name(col)
        canonical = MANUAL_CHECKER_HEADER_ALIASES.get(normalized)
        if canonical and canonical not in existing:
            rename_map[col] = canonical
            existing.add(canonical)

    if rename_map:
        df = df.rename(columns=rename_map)
    return df


def _normalize_text(value: object) -> str:
    return ''.join(ch for ch in str(value or '').upper() if ch.isalnum())


def _manual_upload_synthetic_tag(upload_id: int) -> str:
    return f'{MANUAL_UPLOAD_SYNTHETIC_TAG_PREFIX}{int(upload_id)}'


def _parse_year_level_value(raw: object) -> Optional[int]:
    text = str(raw or '').strip()
    if not text:
        return None
    match = re.search(r'(\d+)', text)
    if not match:
        return None
    try:
        value = int(match.group(1))
    except Exception:
        return None
    return value if value > 0 else None


def _resolve_department_for_program(db: Session, program_value: object) -> Optional[str]:
    departments = db.query(models.Department).order_by(models.Department.department_id.asc()).all()
    if not departments:
        return None

    normalized_program = _normalize_text(program_value)
    if normalized_program:
        aliases = {
            'COMPUTERENGINEERING': ['CPE'],
            'ELECTRONICSENGINEERING': ['ECE'],
            'ELECTRICALENGINEERING': ['EE'],
            'CIVILENGINEERING': ['CE'],
        }
        candidate_codes = aliases.get(normalized_program, [])

        for department in departments:
            department_id = str(getattr(department, 'department_id', '') or '').strip()
            department_code = str(getattr(department, 'department_code', '') or '').strip()
            department_name = str(getattr(department, 'department_name', '') or '').strip()
            normalized_name = _normalize_text(department_name)
            if normalized_program in {_normalize_text(department_id), _normalize_text(department_code), normalized_name}:
                return department.department_id
            if normalized_program in normalized_name:
                return department.department_id
            if department_code and department_code.upper() in candidate_codes:
                return department.department_id

    return departments[0].department_id


def _parse_time_value(raw: object):
    from datetime import time as time_type

    text = str(raw or '').strip().upper().replace(' ', '')
    if not text:
        raise ValueError('Empty time value')

    text = text.replace('NN', 'PM').replace('MN', 'AM')
    if text.endswith('AM') or text.endswith('PM'):
        suffix = text[-2:]
        core = text[:-2]
        hhmm = core.split(':')
        if len(hhmm) < 2:
            raise ValueError(f'Invalid time format: {raw}')
        hour = int(hhmm[0])
        minute = int(hhmm[1])
        if suffix == 'AM':
            if hour == 12:
                hour = 0
        else:
            if hour != 12:
                hour += 12
        return time_type(hour, minute)

    # 24-hour fallback (HH:MM or HH:MM:SS)
    return time_type.fromisoformat(text)


def _expand_day_value(raw: object) -> List[str]:
    text = str(raw or '').strip().upper().replace(' ', '')
    if not text:
        return []

    exact = {
        'MONDAY': ['Monday'],
        'TUESDAY': ['Tuesday'],
        'WEDNESDAY': ['Wednesday'],
        'THURSDAY': ['Thursday'],
        'FRIDAY': ['Friday'],
        'SATURDAY': ['Saturday'],
        'SUNDAY': ['Sunday'],
        'MON': ['Monday'],
        'TUE': ['Tuesday'],
        'WED': ['Wednesday'],
        'THU': ['Thursday'],
        'FRI': ['Friday'],
        'SAT': ['Saturday'],
        'SUN': ['Sunday'],
        'M': ['Monday'],
        'T': ['Tuesday'],
        'W': ['Wednesday'],
        'TH': ['Thursday'],
        'F': ['Friday'],
        'S': ['Saturday'],
        'MW': ['Monday', 'Wednesday'],
        'TTH': ['Tuesday', 'Thursday'],
        'THS': ['Thursday', 'Saturday'],
        'FSA': ['Friday', 'Saturday'],
    }
    if text in exact:
        return exact[text]

    # Generic token scan fallback (supports variants like MWF, TTH, etc.)
    tokens = []
    i = 0
    while i < len(text):
        if text.startswith('TH', i):
            tokens.append('TH')
            i += 2
            continue
        ch = text[i]
        if ch in {'M', 'T', 'W', 'F', 'S'}:
            tokens.append(ch)
        i += 1

    token_map = {
        'M': 'Monday',
        'T': 'Tuesday',
        'W': 'Wednesday',
        'TH': 'Thursday',
        'F': 'Friday',
        'S': 'Saturday',
    }
    days = [token_map[t] for t in tokens if t in token_map]
    return list(dict.fromkeys(days))


def _infer_meeting_type(lec_value: object, lab_value: object, start_time, end_time) -> str:
    def _to_num(v: object) -> float:
        try:
            return float(v)
        except Exception:
            return 0.0

    lec = _to_num(lec_value)
    lab = _to_num(lab_value)

    if lab > 0 and lec <= 0:
        return 'lab'
    if lec > 0 and lab <= 0:
        return 'lecture'

    # If both are present, infer from scheduled duration.
    start_minutes = start_time.hour * 60 + start_time.minute
    end_minutes = end_time.hour * 60 + end_time.minute
    duration = end_minutes - start_minutes
    return 'lab' if duration >= 150 else 'lecture'


def _parse_pay_units_value(raw: object) -> Optional[int]:
    text = str(raw or '').strip()
    if not text:
        return None
    try:
        value = float(text)
    except Exception:
        return None
    if value <= 0:
        return None
    return int(round(value))


def _derive_pay_units_from_lec_lab(lec_value: object, lab_value: object) -> Optional[int]:
    def _to_num(v: object) -> float:
        text = str(v or '').strip()
        if not text:
            return 0.0
        try:
            return float(text)
        except Exception:
            return 0.0

    lec = _to_num(lec_value)
    lab = _to_num(lab_value)
    total = lec + lab
    if total <= 0:
        return None
    return int(round(total))


def _resolve_professor_by_teacher_name(db: Session, teacher_name: str) -> Optional[models.Professor]:
    normalized = _normalize_text(teacher_name)
    if not normalized:
        return None

    raw = str(teacher_name or '').strip()
    last_token = ''
    first_token = ''
    try:
        if ',' in raw:
            last_part, first_part = raw.split(',', 1)
            last_token = _normalize_text(last_part)
            first_token = _normalize_text((first_part or '').strip().split(' ')[0])
        else:
            parts = [p for p in raw.split(' ') if p]
            if parts:
                first_token = _normalize_text(parts[0])
                last_token = _normalize_text(parts[-1])
    except Exception:
        last_token = ''
        first_token = ''

    candidates = db.query(models.Professor).all()
    for prof in candidates:
        lname = str(getattr(prof, 'last_name', '') or '').strip()
        fname = str(getattr(prof, 'first_name', '') or '').strip()
        full1 = _normalize_text(f"{lname},{fname}")
        full2 = _normalize_text(f"{lname} {fname}")
        full3 = _normalize_text(f"{fname} {lname}")
        lname_norm = _normalize_text(lname)
        fname_norm = _normalize_text(fname)

        if last_token and first_token:
            if lname_norm == last_token and fname_norm.startswith(first_token):
                return prof

        if normalized in {full1, full2, full3}:
            return prof
        if normalized.startswith(full1) or normalized.startswith(full2):
            return prof
    return None


def _split_teacher_name_parts(teacher_name: object) -> tuple[str, str]:
    raw = str(teacher_name or '').strip()
    if not raw:
        return 'Manual', 'Upload'
    if ',' in raw:
        last_part, first_part = raw.split(',', 1)
        return (str(first_part or '').strip() or 'Upload')[:50], (str(last_part or '').strip() or 'Manual')[:50]

    parts = [part for part in raw.split() if part]
    if len(parts) == 1:
        return parts[0][:50], 'Manual'
    return (' '.join(parts[:-1]).strip() or 'Manual')[:50], (parts[-1].strip() or 'Upload')[:50]


def _teacher_last_name_key(teacher_name: str) -> str:
    raw = str(teacher_name or '').strip()
    if not raw:
        return ''
    if ',' in raw:
        last_part, _first_part = raw.split(',', 1)
        return _normalize_text(last_part)
    parts = [p for p in raw.split(' ') if p]
    if not parts:
        return ''
    return _normalize_text(parts[-1])


def _resolve_room(db: Session, room_value: object) -> Optional[models.Room]:
    text = str(room_value or '').strip()
    if not text:
        return None

    room = db.query(models.Room).filter(models.Room.room_code == text).first()
    if room:
        return room

    room = db.query(models.Room).filter(models.Room.room_name == text).first()
    if room:
        return room

    if '/' in text:
        primary = text.split('/')[0].strip()
        if primary:
            room = db.query(models.Room).filter(models.Room.room_code == primary).first()
            if room:
                return room

    return None


def _normalize_section_value(section_value: object) -> str:
    text = str(section_value or '').strip().upper()
    return text


def _parse_optional_int(raw: object) -> Optional[int]:
    text = str(raw or '').strip()
    if not text:
        return None
    try:
        return int(float(text))
    except Exception:
        return None


def _ensure_synthetic_course_department(db: Session, course_id: int, department_id: Optional[str]) -> None:
    if not department_id:
        return

    existing = db.query(models.CourseDepartment).filter(
        models.CourseDepartment.course_id == course_id,
        models.CourseDepartment.department_id == department_id,
    ).first()
    if existing:
        return

    db.add(models.CourseDepartment(
        course_id=course_id,
        department_id=department_id,
        is_primary=True,
    ))
    db.flush()


def _ensure_synthetic_offering_professor(db: Session, offering_id: int, professor_id: Optional[int]) -> None:
    if professor_id is None:
        return

    existing = db.query(models.CourseOfferingProfessor).filter(
        models.CourseOfferingProfessor.offering_id == offering_id,
        models.CourseOfferingProfessor.professor_id == professor_id,
    ).first()
    if existing:
        return

    db.add(models.CourseOfferingProfessor(
        offering_id=offering_id,
        professor_id=professor_id,
    ))
    db.flush()


def _get_or_create_upload_only_professor(
    db: Session,
    upload: models.ManualScheduleUpload,
    teacher_name: str,
    department_id: Optional[str],
    professor_cache: dict[str, models.Professor],
) -> tuple[models.Professor, bool]:
    normalized_teacher = _normalize_text(teacher_name)
    if normalized_teacher in professor_cache:
        return professor_cache[normalized_teacher], False

    professor = _resolve_professor_by_teacher_name(db, teacher_name)
    if professor is not None:
        professor_cache[normalized_teacher] = professor
        return professor, False

    tag = _manual_upload_synthetic_tag(upload.upload_id)
    synthetic_index = len(professor_cache) + 1
    first_name, last_name = _split_teacher_name_parts(teacher_name)

    professor = models.Professor(
        employee_id=f'MU{int(upload.upload_id)}P{synthetic_index}'[:20],
        first_name=first_name,
        last_name=last_name,
        department_id=department_id or _resolve_department_for_program(db, None),
        min_teaching_units=0,
        max_teaching_units=99,
        notes=f'{tag}|teacher={teacher_name}',
    )
    db.add(professor)
    db.flush()

    professor_cache[normalized_teacher] = professor
    return professor, True


def _get_or_create_upload_only_room(
    db: Session,
    upload: models.ManualScheduleUpload,
    room_label: str,
    meeting_type: str,
    override_enlisted_count: Optional[int],
    room_cache: dict[str, models.Room],
) -> tuple[models.Room, bool]:
    normalized_room = _normalize_text(room_label)
    if normalized_room in room_cache:
        return room_cache[normalized_room], False

    room = _resolve_room(db, room_label)
    if room is not None:
        room_cache[normalized_room] = room
        return room, False

    tag = _manual_upload_synthetic_tag(upload.upload_id)
    synthetic_index = len(room_cache) + 1
    room = models.Room(
        room_code=f'MU{int(upload.upload_id)}R{synthetic_index}'[:20],
        room_name=str(room_label or f'Upload Room {synthetic_index}')[:100],
        capacity=max(int(override_enlisted_count or 0), 9999),
        is_lab=(meeting_type == 'lab'),
        notes=f'{tag}|room={room_label}',
    )
    db.add(room)
    db.flush()

    room_cache[normalized_room] = room
    return room, True


def _get_or_create_upload_only_course(
    db: Session,
    upload: models.ManualScheduleUpload,
    subject_code: str,
    subject_title: str,
    year_level_value: Optional[int],
    pay_units_value: Optional[int],
    lec_hours: Optional[int],
    lab_hours: Optional[int],
    department_id: Optional[str],
    course_cache: dict[str, models.Course],
) -> tuple[models.Course, bool]:
    normalized_subject = _normalize_text(subject_code)
    if normalized_subject in course_cache:
        return course_cache[normalized_subject], False

    course = db.query(models.Course).filter(models.Course.course_code == subject_code).first()
    if course is not None:
        course_cache[normalized_subject] = course
        return course, False

    tag = _manual_upload_synthetic_tag(upload.upload_id)
    lecture_hours = int(lec_hours or 0)
    lab_hours_value = int(lab_hours or 0)
    derived_units = int(pay_units_value or max(lecture_hours + lab_hours_value, 1))

    course = models.Course(
        course_code=str(subject_code or f'MU{int(upload.upload_id)}')[:20],
        course_name=str(subject_title or subject_code or 'Uploaded Course')[:100],
        year_level=int(year_level_value or 1),
        is_lab=bool(lab_hours_value > 0 and lecture_hours <= 0),
        units=derived_units,
        pay_units=derived_units,
        lecture_hours=lecture_hours,
        lab_hours=lab_hours_value,
        description=f'{tag}|subject_code={subject_code}',
    )
    db.add(course)
    db.flush()

    _ensure_synthetic_course_department(db, course.course_id, department_id)

    course_cache[normalized_subject] = course
    return course, True


def _get_or_create_upload_only_offering(
    db: Session,
    upload: models.ManualScheduleUpload,
    course: models.Course,
    section: str,
    professor_id: Optional[int],
    expected_student_count: Optional[int],
    department_id: Optional[str],
    program_value: object,
    offering_cache: dict[tuple[int, str], models.CourseOffering],
) -> tuple[models.CourseOffering, bool]:
    cache_key = (int(course.course_id), _normalize_text(section))
    if cache_key in offering_cache:
        offering = offering_cache[cache_key]
        _ensure_synthetic_offering_professor(db, offering.offering_id, professor_id)
        return offering, False

    tag = _manual_upload_synthetic_tag(upload.upload_id)
    offering = models.CourseOffering(
        course_id=course.course_id,
        professor_id=professor_id,
        is_professor_locked=professor_id is not None,
        department_id=department_id or _resolve_department_for_program(db, program_value),
        curriculum_note=str(program_value or '')[:255],
        academic_year=upload.academic_year,
        semester=upload.semester,
        section_id=str(section or 'UPLOAD')[:10],
        expected_student_count=expected_student_count,
        notes=f'{tag}|section={section}',
    )
    db.add(offering)
    db.flush()

    _ensure_synthetic_offering_professor(db, offering.offering_id, professor_id)

    offering_cache[cache_key] = offering
    return offering, True


def _manual_upload_payload(
    upload: models.ManualScheduleUpload,
    *,
    hard_violation_count: int = 0,
    soft_violation_count: int = 0,
    raw_rows: Optional[list[models.ManualScheduleRawRow]] = None,
):
    payload = {
        'upload_id': upload.upload_id,
        'filename': upload.filename,
        'uploaded_by': upload.uploaded_by,
        'upload_timestamp': upload.upload_timestamp,
        'academic_year': upload.academic_year,
        'semester': upload.semester,
        'evaluation_mode': str(getattr(upload, 'evaluation_mode', 'partial') or 'partial'),
        'completeness_score': float(getattr(upload, 'completeness_score', 0.0) or 0.0),
        'total_raw_rows': int(getattr(upload, 'total_raw_rows', 0) or 0),
        'total_entries': int(getattr(upload, 'total_entries', 0) or 0),
        'total_violations': int(getattr(upload, 'total_violations', 0) or 0),
        'total_penalty_points': int(getattr(upload, 'total_penalty_points', 0) or 0),
        'hard_violation_count': int(hard_violation_count),
        'soft_violation_count': int(soft_violation_count),
        'validation_status': upload.validation_status,
        'error_summary': upload.error_summary,
        'created_at': upload.created_at,
    }
    if raw_rows is not None:
        payload['raw_rows'] = raw_rows
    return payload


def _get_cached_upload_violation_counts(upload: models.ManualScheduleUpload) -> Optional[tuple[int, int]]:
    summary = str(getattr(upload, 'error_summary', '') or '')
    if not summary:
        return None

    hard_match = re.search(r'Hard violations:\s*(\d+)', summary, flags=re.IGNORECASE)
    soft_match = re.search(r'Soft violations:\s*(\d+)', summary, flags=re.IGNORECASE)
    if not hard_match or not soft_match:
        return None

    try:
        return int(hard_match.group(1)), int(soft_match.group(1))
    except Exception:
        return None


def _get_upload_violation_counts(db: Session, upload_id: int) -> tuple[int, int]:
    count_rows = (
        db.query(
            models.ViolationRule.constraint_type,
            func.count(models.ScheduleViolation.violation_id),
        )
        .join(models.ScheduleViolation, models.ScheduleViolation.rule_id == models.ViolationRule.rule_id)
        .join(models.GeneratedSchedule, models.GeneratedSchedule.schedule_id == models.ScheduleViolation.schedule_id)
        .filter(models.GeneratedSchedule.upload_id == upload_id)
        .group_by(models.ViolationRule.constraint_type)
        .all()
    )

    hard_count = 0
    soft_count = 0
    for constraint_type, count_value in count_rows:
        ctype = str(constraint_type or '').strip().lower()
        count_int = int(count_value or 0)
        if ctype == 'hard':
            hard_count += count_int
        else:
            soft_count += count_int
    return hard_count, soft_count


def _is_hard_rule(rule: models.ViolationRule | None, rule_code: object | None = None) -> bool:
    if rule is not None:
        constraint_type = str(getattr(rule, 'constraint_type', '') or '').strip().lower()
        if constraint_type == 'hard':
            return True
        if constraint_type == 'soft':
            return False
    return str(rule_code or '').strip().upper().startswith('HC')


def _build_hard_violation_error_summary(
    upload: models.ManualScheduleUpload,
    *,
    total_entries: int,
    total_violations: int,
    hard_violation_count: int,
    hard_violation_details: list[str],
) -> str:
    header = [
        f'Uploaded {upload.total_raw_rows} raw rows. {upload.total_raw_rows} fully complete.',
        f'Completeness Score: {upload.completeness_score:.2f}%.',
        f'Full evaluation generated {total_entries} schedule entries.',
        f'Hard constraint violations detected: {hard_violation_count}.',
        f'Total violations: {total_violations}.',
        'Filled data must be revised until all hard constraints are cleared.',
    ]
    if not hard_violation_details:
        return '\n'.join(header)
    return '\n'.join(header + ['', 'Hard Constraint Details:'] + hard_violation_details[:12])


def _compute_upload_metrics(
    db: Session,
    upload: models.ManualScheduleUpload,
    hard_violation_count: int,
    soft_violation_count: int,
) -> dict[str, float | int | bool]:
    schedule_count = int(getattr(upload, 'total_entries', 0) or 0)
    total_penalty = int(getattr(upload, 'total_penalty_points', 0) or 0)
    completeness = float(getattr(upload, 'completeness_score', 0.0) or 0.0)

    thesis_rules = db.query(models.ViolationRule).filter(
        models.ViolationRule.rule_code.isnot(None)
    ).all()
    sum_rule_penalties = 0
    for rule in thesis_rules:
        rule_code = str(getattr(rule, 'rule_code', '') or '').strip().upper()
        if rule_code.startswith('HC') or rule_code.startswith('SC'):
            sum_rule_penalties += int(getattr(rule, 'penalty_points', 0) or 0)

    max_penalty = max(0, schedule_count * sum_rule_penalties)
    points = max(0, max_penalty - total_penalty)

    if schedule_count <= 0:
        csr = 0.0
    else:
        hard_rate = float(hard_violation_count) / float(schedule_count)
        soft_rate = float(soft_violation_count) / float(schedule_count)
        penalty_rate = float(total_penalty) / float(max(1, schedule_count * 10))
        csr = 100.0
        csr -= hard_rate * 100.0
        csr -= soft_rate * 25.0
        csr -= penalty_rate * 25.0
        csr = max(0.0, min(100.0, csr))

    return {
        'schedule_count': schedule_count,
        'total_penalty_points': total_penalty,
        'max_penalty_points': int(max_penalty),
        'points': int(points),
        'csr': float(csr),
        'hard_violation_count': int(hard_violation_count),
        'soft_violation_count': int(soft_violation_count),
        'completeness_score': completeness,
        'has_hard_violations': bool(hard_violation_count > 0),
    }


def _find_local_timeslot_id(
    db: Session,
    validator: ScheduleValidator,
    day_of_week: str,
    start_time,
    end_time,
) -> Optional[int]:
    exact = db.query(models.Timeslot).filter(
        models.Timeslot.day_of_week == day_of_week,
        models.Timeslot.start_time == start_time,
        models.Timeslot.end_time == end_time,
    ).first()
    if exact is not None:
        return int(exact.timeslot_id)

    candidate = (
        db.query(models.Timeslot)
        .filter(
            models.Timeslot.day_of_week == day_of_week,
            models.Timeslot.start_time == start_time,
        )
        .order_by(models.Timeslot.end_time.asc(), models.Timeslot.timeslot_id.asc())
        .first()
    )
    if candidate is None:
        return None

    valid, _msg, _code = validator.check_timeslot_duration(int(candidate.timeslot_id), start_time, end_time)
    if valid:
        return int(candidate.timeslot_id)
    return None


def _build_upload_local_offering_key(subject_code: str, section: str, meeting_type: str) -> str:
    return '|'.join([
        _normalize_text(subject_code),
        _normalize_text(section),
        _normalize_text(meeting_type),
    ])


def _compute_upload_local_report(
    upload: models.ManualScheduleUpload,
    raw_rows: list[models.ManualScheduleRawRow],
    db: Session,
) -> dict[str, object]:
    validator = ScheduleValidator(db)
    rules = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code.isnot(None)).all()
    rule_by_code: dict[str, models.ViolationRule] = {}
    for rule in rules:
        code = str(getattr(rule, 'rule_code', '') or '').strip().upper()
        if code:
            rule_by_code[code] = rule

    rows_by_id = {int(getattr(row, 'raw_row_id')): row for row in raw_rows if getattr(row, 'raw_row_id', None) is not None}
    entries: list[dict[str, object]] = []
    entry_seq = 1

    for row in raw_rows:
        subject_code = str(getattr(row, 'subject_code', '') or '').strip()
        section = _normalize_section_value(getattr(row, 'section', None))
        room_label = str(getattr(row, 'room', '') or '').strip()
        teacher_name = str(getattr(row, 'teacher', '') or '').strip()
        if not subject_code or not section:
            continue

        try:
            start_time = _parse_time_value(getattr(row, 'time_from', None))
            end_time = _parse_time_value(getattr(row, 'time_to', None))
        except Exception:
            continue

        day_values = _expand_day_value(getattr(row, 'day', None))
        if not day_values:
            continue

        meeting_type = _infer_meeting_type(getattr(row, 'lec_units', None), getattr(row, 'lab_units', None), start_time, end_time)
        course = db.query(models.Course).filter(models.Course.course_code == subject_code).first()
        offering = _resolve_upload_offering(db, upload, subject_code, section)
        room = _resolve_room(db, room_label) if room_label else None
        professor = _resolve_professor_by_teacher_name(db, teacher_name) if teacher_name else None
        pay_units = _parse_pay_units_value(getattr(row, 'pay_units', None))
        if pay_units is None:
            pay_units = _derive_pay_units_from_lec_lab(getattr(row, 'lec_units', None), getattr(row, 'lab_units', None))
        if pay_units is None and course is not None:
            try:
                pay_units = int(getattr(course, 'pay_units', 0) or getattr(course, 'units', 0) or 0) or None
            except Exception:
                pay_units = None

        for day_value in day_values:
            timeslot_id = _find_local_timeslot_id(db, validator, day_value, start_time, end_time)
            entries.append({
                'entry_id': entry_seq,
                'raw_row_id': int(getattr(row, 'raw_row_id', 0) or 0),
                'row_index': int(getattr(row, 'row_index', 0) or 0),
                'subject_code': subject_code,
                'section': section,
                'meeting_type': meeting_type,
                'offering_key': _build_upload_local_offering_key(subject_code, section, meeting_type),
                'course_offering': f'{subject_code} {section}'.strip(),
                'teacher_name': teacher_name,
                'teacher_key': _normalize_text(teacher_name),
                'professor': professor,
                'offering': offering,
                'room_label': room_label,
                'room_key': _normalize_text(room_label),
                'room': room,
                'room_code': str(getattr(room, 'room_code', '') or room_label).strip(),
                'room_name': str(getattr(room, 'room_name', '') or '').strip(),
                'day_of_week': day_value,
                'start_time': start_time,
                'end_time': end_time,
                'timeslot_id': timeslot_id,
                'course': course,
                'row': row,
                'pay_units': pay_units,
                'no_of_enlisted': _parse_optional_int(getattr(row, 'no_of_enlisted', None)),
                'year_level': _parse_year_level_value(getattr(row, 'year_level', None)),
            })
            entry_seq += 1

    all_violations: list[dict[str, object]] = []
    summary_by_rule: dict[str, dict[str, object]] = {}
    hard_count = 0
    soft_count = 0
    total_penalty = 0

    recorded_keys: set[tuple[object, ...]] = set()

    def append_violation(entry: dict[str, object], rule_code: str, message: str) -> None:
        nonlocal hard_count, soft_count, total_penalty
        code = str(rule_code or '').strip().upper()
        if not code:
            return
        dedupe_key = (
            code,
            int(entry.get('entry_id', 0) or 0),
            str(message or ''),
        )
        if dedupe_key in recorded_keys:
            return
        recorded_keys.add(dedupe_key)

        rule = rule_by_code.get(code)
        constraint_type = str(getattr(rule, 'constraint_type', '') or '').strip().lower() if rule is not None else ('hard' if code.startswith('HC') else 'soft')
        penalty = int(getattr(rule, 'penalty_points', 0) or 0) if rule is not None else 0
        if constraint_type == 'hard':
            hard_count += 1
        else:
            soft_count += 1
        total_penalty += penalty

        summary = summary_by_rule.get(code)
        if summary is None:
            summary_by_rule[code] = {
                'rule_code': code,
                'rule_name': str(getattr(rule, 'rule_name', '') or code),
                'constraint_type': constraint_type,
                'count': 1,
            }
        else:
            summary['count'] = int(summary.get('count', 0)) + 1

        all_violations.append({
            'violation_id': len(all_violations) + 1,
            'schedule_id': int(entry.get('raw_row_id', 0) or entry.get('entry_id', 0) or 0),
            'offering_id': None,
            'rule_code': code,
            'rule_name': str(getattr(rule, 'rule_name', '') or code),
            'constraint_type': constraint_type,
            'violation_details': message,
            'violation_details_human': message,
            'penalty_points': penalty,
            'course_code': str(entry.get('subject_code', '') or ''),
            'course_name': str(getattr(entry.get('course'), 'course_name', '') or getattr(entry.get('row'), 'subject_title', '') or ''),
            'section_id': str(entry.get('section', '') or ''),
            'course_offering': str(entry.get('course_offering', '') or ''),
            'room_id': int(getattr(entry.get('room'), 'room_id', 0) or 0) or None,
            'room_code': str(entry.get('room_code', '') or ''),
            'room_name': str(entry.get('room_name', '') or ''),
            'day_of_week': entry.get('day_of_week'),
            'start_time': entry.get('start_time'),
            'end_time': entry.get('end_time'),
        })

    def entry_sort_key(entry: dict[str, object]) -> tuple[object, object, int]:
        return (
            entry.get('start_time'),
            entry.get('end_time'),
            int(entry.get('entry_id', 0) or 0),
        )

    def entry_kind(entry: dict[str, object]) -> str:
        meeting_type = str(entry.get('meeting_type', '') or '').strip().lower()
        return 'lab' if meeting_type.startswith('lab') else 'lecture'

    def teacher_label(entry: dict[str, object]) -> str:
        teacher_name = str(entry.get('teacher_name', '') or '').strip()
        if teacher_name:
            return teacher_name
        professor = entry.get('professor')
        if professor is not None:
            return _format_professor_name(professor)
        return 'Unknown'

    for entry in entries:
        room = entry.get('room')
        professor = entry.get('professor')
        course = entry.get('course')
        offering = entry.get('offering')
        meeting_type = str(entry.get('meeting_type', '') or '')
        room_id = int(getattr(room, 'room_id', 0) or 0) if room is not None else None
        professor_id = int(getattr(professor, 'professor_id', 0) or 0) if professor is not None else None
        timeslot_id = entry.get('timeslot_id')
        if room is not None and entry.get('no_of_enlisted') is not None:
            if int(entry['no_of_enlisted']) > int(getattr(room, 'capacity', 0) or 0):
                append_violation(entry, 'HC4', f"Expected {int(entry['no_of_enlisted'])} students for {entry['course_offering']}, room {entry['room_code'] or entry['room_name']} capacity is {int(getattr(room, 'capacity', 0) or 0)}")

        if str(entry.get('meeting_type')) == 'lab' and room is not None and not bool(getattr(room, 'is_lab', False)):
            append_violation(entry, 'HC5', f"Lab meeting scheduled in non-lab room {entry['room_code'] or entry['room_name'] or entry['room_label']}")

        if timeslot_id is None:
            append_violation(entry, 'HC6', f"Scheduled duration for {entry['course_offering']} at {entry['day_of_week']} {entry['start_time']}-{entry['end_time']} does not align with the active timeslot grid")
        else:
            valid, msg, code = validator.check_activity_period(int(timeslot_id))
            if not valid and code:
                append_violation(entry, code, msg)
            if room_id is not None:
                valid, msg, code = validator.check_custodian_availability(int(room_id), entry['start_time'], entry['end_time'])
                if not valid and code:
                    append_violation(entry, code, msg)
            if professor_id is not None:
                covered_ids = validator._covered_timeslot_ids(int(timeslot_id), str(entry['day_of_week']), entry['start_time'], entry['end_time'])
                for covered_id in covered_ids:
                    valid, msg, code = validator.check_professor_timeslot_constraints(int(professor_id), int(covered_id))
                    if not valid and code:
                        append_violation(entry, code, msg)
                    valid, msg, code = validator.check_professor_preference(int(professor_id), int(covered_id))
                    if not valid and code:
                        append_violation(entry, code, msg)

        year_level = int(entry.get('year_level') or int(getattr(course, 'year_level', 0) or 0) or 0)
        if year_level == 1:
            cutoff = validator.check_first_year_late_rule
            if course is not None:
                late_offering = db.query(models.CourseOffering).filter(models.CourseOffering.course_id == course.course_id).order_by(models.CourseOffering.academic_year.desc(), models.CourseOffering.semester.desc(), models.CourseOffering.offering_id.desc()).first()
                if late_offering is not None:
                    valid, msg, code = cutoff(int(late_offering.offering_id), entry['start_time'], entry['end_time'])
                    if not valid and code:
                        append_violation(entry, code, msg)
            else:
                late_cutoff = time(18, 0)
                if entry['start_time'] >= late_cutoff or entry['end_time'] > late_cutoff:
                    append_violation(entry, 'SC4', f"First-year course {entry['course_offering']} is scheduled {entry['start_time']}–{entry['end_time']} (cutoff {late_cutoff})")

        if offering is not None:
            offering_id = int(getattr(offering, 'offering_id', 0) or 0)
            if offering_id and (
                professor_id is not None
                or (bool(getattr(offering, 'is_professor_locked', True)) and getattr(offering, 'professor_id', None) is None)
            ):
                valid, msg, code = validator.check_professor_mastery(offering_id, override_professor_id=professor_id)
                if not valid and code:
                    append_violation(entry, code, msg)

            if offering_id and room_id is not None and meeting_type:
                for valid, msg, code in validator.check_offering_room_timeslot_locks(
                    offering_id,
                    meeting_type=meeting_type,
                    room_id=int(room_id),
                    timeslot_id=int(timeslot_id) if timeslot_id is not None else None,
                ):
                    if not valid and code:
                        append_violation(entry, code, msg)

                valid, msg, code = validator.check_meeting_pattern(
                    offering_id,
                    meeting_type=meeting_type,
                    day_of_week=str(entry['day_of_week']),
                )
                if not valid and code:
                    append_violation(entry, code, msg)

                course_obj = course if course is not None else getattr(offering, 'course', None)
                course_code = str(getattr(course_obj, 'course_code', '') or getattr(offering, 'course_id', '') or '').strip()
                allowed_rooms, preferred_rooms = validator._get_course_room_policy(int(getattr(offering, 'course_id', 0) or 0), meeting_type)
                if allowed_rooms is not None and int(room_id) not in allowed_rooms:
                    type_compatible = True
                    if meeting_type == 'lab' and room is not None and not bool(getattr(room, 'is_lab', False)):
                        type_compatible = False
                    if type_compatible:
                        append_violation(entry, 'CR2', f"Course {course_code or getattr(offering, 'course_id', '')} has preferred rooms configured; room {entry['room_code'] or entry['room_name'] or room_id} is not in the preferred list for {meeting_type}.")
                    else:
                        append_violation(entry, 'CR1', f"Course {course_code or getattr(offering, 'course_id', '')} has allowed rooms configured; room {entry['room_code'] or entry['room_name'] or room_id} is not allowed for {meeting_type} (room type incompatible).")
                elif preferred_rooms and int(room_id) not in preferred_rooms:
                    append_violation(entry, 'CR2', f"Course {course_code or getattr(offering, 'course_id', '')} has preferred rooms configured; room {entry['room_code'] or entry['room_name'] or room_id} is not preferred for {meeting_type}.")

            if offering_id and timeslot_id is not None and meeting_type:
                course_obj = course if course is not None else getattr(offering, 'course', None)
                course_id = int(getattr(course_obj, 'course_id', 0) or 0) if course_obj is not None else 0
                if course_id:
                    covered_ids = validator._covered_timeslot_ids(int(timeslot_id), str(entry['day_of_week']), entry['start_time'], entry['end_time'])
                    rows = db.query(models.CourseTimeslot).filter(
                        models.CourseTimeslot.course_id == course_id,
                        models.CourseTimeslot.meeting_type == meeting_type,
                    ).all()
                    if rows:
                        required_ids = {int(r.timeslot_id) for r in rows if bool(getattr(r, 'is_required', False))}
                        if required_ids:
                            allowed_ids = {int(r.timeslot_id) for r in rows}
                            if any(int(covered_id) not in allowed_ids for covered_id in covered_ids):
                                append_violation(entry, 'HC16', f"Course {getattr(course_obj, 'course_code', course_id)} not allowed at one or more timeslots for {meeting_type}")
                            elif not any(int(covered_id) in required_ids for covered_id in covered_ids):
                                append_violation(entry, 'HC16', f"Course {getattr(course_obj, 'course_code', course_id)} must be scheduled in a required timeslot for {meeting_type}")

    for idx, left in enumerate(entries):
        for right in entries[idx + 1:]:
            if str(left['day_of_week']) != str(right['day_of_week']):
                continue
            if not _times_overlap_range(left['start_time'], left['end_time'], right['start_time'], right['end_time']):
                continue

            if left.get('teacher_key') and left['teacher_key'] == right.get('teacher_key'):
                message = f"Professor {left['teacher_name']} conflict at {left['day_of_week']} {left['start_time']}-{left['end_time']}"
                append_violation(left, 'HC2', message)
                append_violation(right, 'HC2', message)

            if left.get('room_key') and left['room_key'] == right.get('room_key'):
                message = f"Room {left['room_code'] or left['room_name'] or left['room_label']} conflict at {left['day_of_week']} {left['start_time']}-{left['end_time']}"
                append_violation(left, 'HC3', message)
                append_violation(right, 'HC3', message)

    by_offering_day: dict[tuple[str, str], dict[str, object]] = {}
    for entry in entries:
        key = (str(entry['offering_key']), str(entry['day_of_week']))
        bucket = by_offering_day.setdefault(key, {'rooms': set(), 'entries': []})
        if entry.get('room_key'):
            bucket['rooms'].add(str(entry['room_key']))
        bucket['entries'].append(entry)

    for (_offering_key, day_value), bucket in by_offering_day.items():
        if len(bucket['rooms']) <= 1:
            continue
        room_labels = sorted({str(e.get('room_code') or e.get('room_name') or e.get('room_label') or '') for e in bucket['entries'] if str(e.get('room_code') or e.get('room_name') or e.get('room_label') or '').strip()})
        for entry in bucket['entries']:
            append_violation(entry, 'HC1', f"Offering {entry['course_offering']} ({entry['meeting_type']}) is scheduled in multiple rooms on {day_value}: {room_labels}")

    teacher_day_entries: dict[tuple[str, str], list[dict[str, object]]] = {}
    teacher_entries_by_key: dict[str, list[dict[str, object]]] = {}
    teacher_names: dict[str, str] = {}
    section_day_entries: dict[tuple[str, str], list[dict[str, object]]] = {}

    for entry in entries:
        teacher_key = str(entry.get('teacher_key', '') or '').strip()
        day_value = str(entry.get('day_of_week', '') or '').strip()
        if teacher_key and day_value:
            teacher_day_entries.setdefault((teacher_key, day_value), []).append(entry)
            teacher_entries_by_key.setdefault(teacher_key, []).append(entry)
            teacher_names.setdefault(teacher_key, teacher_label(entry))

        section_value = str(entry.get('section', '') or '').strip()
        if section_value and day_value:
            section_day_entries.setdefault((section_value, day_value), []).append(entry)

    try:
        from app.solvers.shared import _build_consecutive_triplets
    except Exception:
        _build_consecutive_triplets = None

    if _build_consecutive_triplets is not None and teacher_day_entries:
        try:
            sc5_max_gap_min = int((os.getenv('SC5_MAX_GAP_MINUTES', '90') or '90').strip())
            sc5_max_gap_min = max(0, sc5_max_gap_min)
        except Exception:
            sc5_max_gap_min = 90

        timeslots = db.query(models.Timeslot).filter(models.Timeslot.is_blocked == False).all()  # noqa: E712
        ts_by_id = {int(t.timeslot_id): t for t in timeslots if t is not None and getattr(t, 'timeslot_id', None) is not None}
        triplets_by_day: dict[str, list[tuple[int, int, int]]] = {}
        for t1, t2, t3 in _build_consecutive_triplets(timeslots):
            ts1 = ts_by_id.get(int(t1))
            if ts1 is None:
                continue
            triplets_by_day.setdefault(str(ts1.day_of_week), []).append((int(t1), int(t2), int(t3)))

        occupancy: set[tuple[str, str, int]] = set()
        occupied_entry: dict[tuple[str, str, int], dict[str, object]] = {}
        for entry in entries:
            teacher_key = str(entry.get('teacher_key', '') or '').strip()
            day_value = str(entry.get('day_of_week', '') or '').strip()
            timeslot_id = entry.get('timeslot_id')
            if not teacher_key or not day_value or timeslot_id is None:
                continue
            covered_ids = validator._covered_timeslot_ids(int(timeslot_id), day_value, entry['start_time'], entry['end_time'])
            for covered_id in covered_ids:
                key = (teacher_key, day_value, int(covered_id))
                occupancy.add(key)
                occupied_entry.setdefault(key, entry)

        for (teacher_key, day_value), _items in teacher_day_entries.items():
            for t1, t2, t3 in triplets_by_day.get(day_value, []):
                left_key = (teacher_key, day_value, int(t1))
                middle_key = (teacher_key, day_value, int(t2))
                right_key = (teacher_key, day_value, int(t3))
                if left_key not in occupancy or right_key not in occupancy or middle_key in occupancy:
                    continue
                middle_slot = ts_by_id.get(int(t2))
                if middle_slot is None:
                    continue
                gap_minutes = ((int(middle_slot.end_time.hour) * 60 + int(middle_slot.end_time.minute)) - (int(middle_slot.start_time.hour) * 60 + int(middle_slot.start_time.minute)))
                if gap_minutes <= int(sc5_max_gap_min):
                    continue
                rep_entry = occupied_entry.get(left_key) or occupied_entry.get(right_key)
                if rep_entry is None:
                    continue
                append_violation(
                    rep_entry,
                    'SC5',
                    (
                        f"Professor {teacher_names.get(teacher_key, 'Unknown')} has a long gap on {day_value} between consecutive classes: "
                        f"occupied {ts_by_id[int(t1)].start_time}-{ts_by_id[int(t1)].end_time}, "
                        f"idle {middle_slot.start_time}-{middle_slot.end_time} ({int(gap_minutes)} min; max {int(sc5_max_gap_min)} min), "
                        f"occupied {ts_by_id[int(t3)].start_time}-{ts_by_id[int(t3)].end_time}"
                    ),
                )

    for (teacher_key, day_value), bucket in teacher_day_entries.items():
        items = sorted(bucket, key=entry_sort_key)
        for idx in range(len(items) - 2):
            first = items[idx]
            second = items[idx + 1]
            third = items[idx + 2]
            if not (first['end_time'] == second['start_time'] and second['end_time'] == third['start_time']):
                continue
            kinds = (entry_kind(first), entry_kind(second), entry_kind(third))
            teacher_name = teacher_names.get(teacher_key, 'Unknown')
            if kinds == ('lecture', 'lecture', 'lecture'):
                for entry in (first, second, third):
                    append_violation(entry, 'HC7', f"Professor {teacher_name} has 3 consecutive lectures on {day_value}")
            elif kinds == ('lecture', 'lecture', 'lab'):
                for entry in (first, second, third):
                    append_violation(entry, 'HC7', f"Professor {teacher_name} has lecture-lecture-lab consecutive on {day_value}")

        for idx in range(len(items) - 1):
            first = items[idx]
            second = items[idx + 1]
            if first['end_time'] == second['start_time'] and entry_kind(first) == 'lab' and entry_kind(second) == 'lab':
                append_violation(first, 'HC9', f"Two consecutive lab classes for professor_id={teacher_key} on {day_value}")
                append_violation(second, 'HC9', f"Two consecutive lab classes for professor_id={teacher_key} on {day_value}")

    for (section_value, day_value), bucket in section_day_entries.items():
        items = sorted(bucket, key=entry_sort_key)
        for idx in range(len(items) - 2):
            first = items[idx]
            second = items[idx + 1]
            third = items[idx + 2]
            if not (first['end_time'] == second['start_time'] and second['end_time'] == third['start_time']):
                continue
            kinds = (entry_kind(first), entry_kind(second), entry_kind(third))
            if kinds == ('lecture', 'lecture', 'lecture'):
                for entry in (first, second, third):
                    append_violation(entry, 'HC8', f"Section {section_value} has 3 consecutive lectures on {day_value}")
            elif kinds == ('lecture', 'lecture', 'lab'):
                for entry in (first, second, third):
                    append_violation(entry, 'HC8', f"Section {section_value} has lecture-lecture-lab consecutive on {day_value}")

        for idx in range(len(items) - 1):
            first = items[idx]
            second = items[idx + 1]
            if first['end_time'] == second['start_time'] and entry_kind(first) == 'lab' and entry_kind(second) == 'lab':
                append_violation(first, 'HC9', f"Two consecutive lab classes for section_id={section_value} on {day_value}")
                append_violation(second, 'HC9', f"Two consecutive lab classes for section_id={section_value} on {day_value}")

    for teacher_key, teacher_entries in teacher_entries_by_key.items():
        rep_entry = sorted(teacher_entries, key=entry_sort_key)[0]
        professor = next((entry.get('professor') for entry in teacher_entries if entry.get('professor') is not None), None)
        if professor is not None:
            offering_units: dict[str, int] = {}
            for entry in teacher_entries:
                pay_units = entry.get('pay_units')
                if pay_units is None:
                    continue
                offering_key = str(entry.get('offering_key', '') or '')
                if not offering_key:
                    continue
                offering_units[offering_key] = max(offering_units.get(offering_key, 0), int(pay_units))
            if offering_units:
                total_units = sum(offering_units.values())
                max_units = int(getattr(professor, 'max_teaching_units', 27) or 27)
                if total_units > max_units:
                    append_violation(rep_entry, 'SC2', f"{teacher_names.get(teacher_key, 'Unknown')} total teaching pay units {total_units} exceeds {max_units}")

        day_idx = {
            'Monday': 0,
            'Tuesday': 1,
            'Wednesday': 2,
            'Thursday': 3,
            'Friday': 4,
            'Saturday': 5,
            'Sunday': 6,
        }
        idx_day = {value: key for key, value in day_idx.items()}
        day_indices = sorted({int(day_idx[day]) for (_key, day) in teacher_day_entries.keys() if _key == teacher_key and day in day_idx})
        if not day_indices:
            continue

        distinct_days = len(day_indices)
        span = int(day_indices[-1] - day_indices[0] + 1)
        gaps = int(max(0, span - distinct_days))
        teacher_name = teacher_names.get(teacher_key, 'Unknown')

        if distinct_days > 4:
            excess = int(distinct_days - 4)
            for offset in range(excess):
                day_name = idx_day.get(day_indices[-1 - offset])
                rep_day_entries = teacher_day_entries.get((teacher_key, str(day_name)), teacher_entries)
                rep_entry = sorted(rep_day_entries, key=entry_sort_key)[0]
                append_violation(
                    rep_entry,
                    'SC6',
                    (
                        f"Professor {teacher_name} teaches on {distinct_days} distinct days ({', '.join(idx_day.get(index, str(index)) for index in day_indices)}); "
                        f"prefer no more than 4 teaching days (excess: {excess})."
                    ),
                )

        if gaps > 0:
            rep_entry = sorted(teacher_entries, key=entry_sort_key)[0]
            missing_days = [idx_day.get(index, str(index)) for index in range(day_indices[0], day_indices[-1] + 1) if index not in set(day_indices)]
            for missing_day in missing_days:
                append_violation(
                    rep_entry,
                    'SC6',
                    (
                        f"Professor {teacher_name} teaching days are non-consecutive ({', '.join(idx_day.get(index, str(index)) for index in day_indices)}); "
                        f"missing day inside span: {missing_day}."
                    ),
                )

    summary = sorted(
        list(summary_by_rule.values()),
        key=lambda item: (-int(item.get('count', 0)), str(item.get('rule_code', ''))),
    )

    dummy_upload = type('UploadMetrics', (), {
        'total_entries': len(entries),
        'total_penalty_points': total_penalty,
        'completeness_score': float(getattr(upload, 'completeness_score', 0.0) or 0.0),
    })()
    metrics = _compute_upload_metrics(db, dummy_upload, hard_violation_count=hard_count, soft_violation_count=soft_count)

    lines = [
        'Upload-local evaluation was used because one or more rows do not have a safe 1:1 match in the current master data.',
        'Metrics were computed from uploaded rows plus non-destructive master-data lookups only.',
        f'Upload-local entries evaluated: {len(entries)}.',
        f'Hard violations: {hard_count}.',
        f'Soft violations: {soft_count}.',
        f'Total violations: {hard_count + soft_count}.',
    ]
    if summary:
        lines.extend(['', 'Upload-local violation summary:'])
        for item in summary[:12]:
            lines.append(f"{item['rule_code']}: {item['count']}")

    return {
        'entries': entries,
        'total_entries': len(entries),
        'total_violations': hard_count + soft_count,
        'total_penalty_points': total_penalty,
        'hard_violation_count': hard_count,
        'soft_violation_count': soft_count,
        'validation_status': 'invalid' if hard_count > 0 else 'validated',
        'summary': summary,
        'violations': all_violations,
        'metrics': metrics,
        'summary_text': '\n'.join(lines),
    }


def _get_upload_counts_with_local_fallback(
    upload: models.ManualScheduleUpload,
    db: Session,
    *,
    force_local_report: bool = False,
) -> tuple[int, int, Optional[dict[str, object]]]:
    hard_count, soft_count = _get_upload_violation_counts(db, int(upload.upload_id))
    if (hard_count > 0 or soft_count > 0) and not force_local_report:
        return hard_count, soft_count, None

    if str(getattr(upload, 'evaluation_mode', 'partial') or 'partial') != 'full':
        return hard_count, soft_count, None

    cached_counts = _get_cached_upload_violation_counts(upload)
    if cached_counts is not None and not force_local_report:
        return int(cached_counts[0]), int(cached_counts[1]), None

    has_generated_schedules = db.query(models.GeneratedSchedule.schedule_id).filter(
        models.GeneratedSchedule.upload_id == int(upload.upload_id)
    ).first()
    if has_generated_schedules is not None:
        return hard_count, soft_count, None

    raw_rows = db.query(models.ManualScheduleRawRow).filter(
        models.ManualScheduleRawRow.upload_id == int(upload.upload_id)
    ).order_by(models.ManualScheduleRawRow.row_index.asc()).all()
    stats = _raw_row_completeness_stats(raw_rows)
    if not raw_rows or stats['total_rows'] == 0 or stats['complete_rows'] != stats['total_rows']:
        return hard_count, soft_count, None

    report = _compute_upload_local_report(upload, raw_rows, db)
    return int(report['hard_violation_count']), int(report['soft_violation_count']), report


def _build_raw_rows_csv(raw_rows: list[models.ManualScheduleRawRow]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        'PROGRAM', 'YEAR_LEVEL', 'SUBJ_CODE', 'SECTION', 'SUBJECT_TITLE',
        'PAY_UNIT', 'LEC', 'LAB', 'DAY', 'TIMEFROM', 'TIMETO', 'ROOM',
        'TEACHER', 'NO_OF_ENLISTED', 'VALIDATION_STATUS', 'STATUS_MESSAGE'
    ])
    for row in raw_rows:
        writer.writerow([
            getattr(row, 'program', None) or '',
            getattr(row, 'year_level', None) or '',
            getattr(row, 'subject_code', None) or '',
            getattr(row, 'section', None) or '',
            getattr(row, 'subject_title', None) or '',
            getattr(row, 'pay_units', None) or '',
            getattr(row, 'lec_units', None) or '',
            getattr(row, 'lab_units', None) or '',
            getattr(row, 'day', None) or '',
            getattr(row, 'time_from', None) or '',
            getattr(row, 'time_to', None) or '',
            getattr(row, 'room', None) or '',
            getattr(row, 'teacher', None) or '',
            getattr(row, 'no_of_enlisted', None) or '',
            getattr(row, 'validation_status', None) or '',
            getattr(row, 'status_message', None) or '',
        ])
    return buffer.getvalue()


def _raw_row_completeness_stats(raw_rows: list[models.ManualScheduleRawRow]) -> dict[str, int]:
    missing_rooms = 0
    missing_teachers = 0
    complete_rows = 0
    for row in raw_rows:
        has_room = bool(str(getattr(row, 'room', '') or '').strip())
        has_teacher = bool(str(getattr(row, 'teacher', '') or '').strip())
        if not has_room:
            missing_rooms += 1
        if not has_teacher:
            missing_teachers += 1
        if bool(getattr(row, 'is_valid', False)):
            complete_rows += 1
    return {
        'total_rows': len(raw_rows),
        'complete_rows': complete_rows,
        'missing_rooms': missing_rooms,
        'missing_teachers': missing_teachers,
    }


def _build_partial_upload_summary(
    upload: models.ManualScheduleUpload,
    raw_rows: list[models.ManualScheduleRawRow],
    *,
    prefix_lines: Optional[list[str]] = None,
) -> str:
    stats = _raw_row_completeness_stats(raw_rows)
    lines = [
        f'Uploaded {stats["total_rows"]} raw rows. {stats["complete_rows"]} fully complete.',
        f'Completeness Score: {upload.completeness_score:.2f}%.',
    ]
    if prefix_lines:
        lines.extend([line for line in prefix_lines if str(line or '').strip()])

    pending_lines = [
        f'Row {row.row_index}: {row.status_message}'
        for row in raw_rows
        if not bool(getattr(row, 'is_valid', False))
    ]
    if pending_lines:
        lines.extend(['', 'Partial Validation Details:'])
        lines.extend(pending_lines)
    return '\n'.join(lines)


def _cleanup_upload_only_master_records(upload_id: int, db: Session) -> None:
    synthetic_tag = _manual_upload_synthetic_tag(upload_id)

    synthetic_offerings = db.query(models.CourseOffering).filter(
        models.CourseOffering.notes.like(f'{synthetic_tag}%')
    ).all()
    for offering in synthetic_offerings:
        db.delete(offering)

    db.flush()

    synthetic_courses = db.query(models.Course).filter(
        models.Course.description.like(f'{synthetic_tag}%')
    ).all()
    for course in synthetic_courses:
        db.delete(course)

    synthetic_professors = db.query(models.Professor).filter(
        models.Professor.notes.like(f'{synthetic_tag}%')
    ).all()
    for professor in synthetic_professors:
        db.delete(professor)

    synthetic_rooms = db.query(models.Room).filter(
        models.Room.notes.like(f'{synthetic_tag}%')
    ).all()
    for room in synthetic_rooms:
        db.delete(room)

    db.flush()


def _resolve_upload_offering(
    db: Session,
    upload: models.ManualScheduleUpload,
    subject_code: str,
    section: str,
) -> Optional[models.CourseOffering]:
    course = db.query(models.Course).filter(models.Course.course_code == subject_code).first()
    if not course:
        return None

    section_text = _normalize_section_value(section)
    section_prefix_match = re.match(r'^([A-Z]{2}\d{2})', section_text)
    section_prefix = section_prefix_match.group(1) if section_prefix_match else section_text

    offering = db.query(models.CourseOffering).filter(
        models.CourseOffering.course_id == course.course_id,
        models.CourseOffering.section_id == section_text,
        models.CourseOffering.academic_year == upload.academic_year,
        models.CourseOffering.semester == upload.semester,
    ).first()
    if offering:
        return offering

    if section_prefix and section_prefix != section_text:
        offering = db.query(models.CourseOffering).filter(
            models.CourseOffering.course_id == course.course_id,
            models.CourseOffering.section_id.like(f'{section_prefix}%'),
            models.CourseOffering.academic_year == upload.academic_year,
            models.CourseOffering.semester == upload.semester,
        ).order_by(models.CourseOffering.section_id.asc(), models.CourseOffering.offering_id.asc()).first()
        if offering:
            return offering

    offering = db.query(models.CourseOffering).filter(
        models.CourseOffering.course_id == course.course_id,
        models.CourseOffering.section_id == section_text,
    ).order_by(
        models.CourseOffering.academic_year.desc(),
        models.CourseOffering.semester.desc(),
        models.CourseOffering.offering_id.desc(),
    ).first()
    if offering:
        return offering

    if section_prefix and section_prefix != section_text:
        return db.query(models.CourseOffering).filter(
            models.CourseOffering.course_id == course.course_id,
            models.CourseOffering.section_id.like(f'{section_prefix}%'),
        ).order_by(
            models.CourseOffering.academic_year.desc(),
            models.CourseOffering.semester.desc(),
            models.CourseOffering.section_id.asc(),
            models.CourseOffering.offering_id.desc(),
        ).first()

    return None


def _clear_upload_evaluation(upload_id: int, db: Session) -> None:
    schedules = db.query(models.GeneratedSchedule).filter(
        models.GeneratedSchedule.upload_id == upload_id
    ).all()
    for schedule in schedules:
        db.delete(schedule)

    logs = db.query(models.ManualScheduleReconstructionLog).filter(
        models.ManualScheduleReconstructionLog.upload_id == upload_id
    ).all()
    for log in logs:
        db.delete(log)

    raw_rows = db.query(models.ManualScheduleRawRow).filter(
        models.ManualScheduleRawRow.upload_id == upload_id
    ).all()
    for row in raw_rows:
        row.generated_schedule_id = None
        if row.is_valid:
            row.validation_status = 'pass'
            row.status_message = 'Row data complete. Pending full evaluation.'

    _cleanup_upload_only_master_records(upload_id, db)
    db.flush()


def _times_overlap_range(start1, end1, start2, end2) -> bool:
    return not (end1 <= start2 or end2 <= start1)


def _format_professor_name(professor: models.Professor) -> str:
    return f"{str(getattr(professor, 'last_name', '') or '').strip()}, {str(getattr(professor, 'first_name', '') or '').strip()}".strip(', ').strip()


def _find_teacher_from_raw_rows(raw_rows: list[models.ManualScheduleRawRow], row: models.ManualScheduleRawRow) -> Optional[str]:
    subject_code = str(getattr(row, 'subject_code', '') or '').strip()
    section = _normalize_section_value(getattr(row, 'section', None))
    for other in raw_rows:
        if int(getattr(other, 'raw_row_id', 0) or 0) == int(getattr(row, 'raw_row_id', 0) or 0):
            continue
        if str(getattr(other, 'subject_code', '') or '').strip() != subject_code:
            continue
        if _normalize_section_value(getattr(other, 'section', None)) != section:
            continue
        teacher_name = str(getattr(other, 'teacher', '') or '').strip()
        if teacher_name:
            return teacher_name
    return None


def _teacher_conflicts_with_raw_rows(
    raw_rows: list[models.ManualScheduleRawRow],
    row: models.ManualScheduleRawRow,
    teacher_name: str,
) -> bool:
    normalized_teacher = _normalize_text(teacher_name)
    if not normalized_teacher:
        return False

    try:
        start_time = _parse_time_value(getattr(row, 'time_from', None))
        end_time = _parse_time_value(getattr(row, 'time_to', None))
    except Exception:
        return False

    day_values = _expand_day_value(getattr(row, 'day', None))
    if not day_values:
        return False

    for other in raw_rows:
        if int(getattr(other, 'raw_row_id', 0) or 0) == int(getattr(row, 'raw_row_id', 0) or 0):
            continue

        other_teacher = str(getattr(other, 'teacher', '') or '').strip()
        if _normalize_text(other_teacher) != normalized_teacher:
            continue

        try:
            other_start = _parse_time_value(getattr(other, 'time_from', None))
            other_end = _parse_time_value(getattr(other, 'time_to', None))
        except Exception:
            continue

        other_days = _expand_day_value(getattr(other, 'day', None))
        for day_value in day_values:
            if day_value not in other_days:
                continue
            if _times_overlap_range(start_time, end_time, other_start, other_end):
                return True

    return False


def _synthetic_teacher_placeholder_name(
    upload: models.ManualScheduleUpload,
    row: models.ManualScheduleRawRow,
    slot_index: int,
) -> str:
    program_value = str(getattr(row, 'program', '') or getattr(upload, 'notes', '') or '').strip()
    program_tokens = [token for token in re.split(r'[^A-Za-z0-9]+', program_value.upper()) if token]
    base = program_tokens[-1] if program_tokens else 'MANUAL'
    return f'{base}_PROF{int(slot_index):02d}'


def _assign_synthetic_teacher_placeholders(
    upload: models.ManualScheduleUpload,
    raw_rows: list[models.ManualScheduleRawRow],
    db: Session,
) -> bool:
    missing_teacher_rows = [
        row for row in raw_rows
        if not str(getattr(row, 'teacher', '') or '').strip()
        and str(getattr(row, 'subject_code', '') or '').strip()
        and str(getattr(row, 'section', '') or '').strip()
        and _expand_day_value(getattr(row, 'day', None))
        and getattr(row, 'time_from', None)
        and getattr(row, 'time_to', None)
    ]
    if not missing_teacher_rows:
        return False

    changed = False
    placeholder_names: list[str] = []

    for row in missing_teacher_rows:
        assigned_name: Optional[str] = None
        for placeholder_name in placeholder_names:
            if not _teacher_conflicts_with_raw_rows(raw_rows, row, placeholder_name):
                assigned_name = placeholder_name
                break

        if not assigned_name:
            assigned_name = _synthetic_teacher_placeholder_name(upload, row, len(placeholder_names) + 1)
            placeholder_names.append(assigned_name)

        row.teacher = assigned_name
        changed = True
        db.add(models.ManualScheduleReconstructionLog(
            upload_id=upload.upload_id,
            raw_row_id=row.raw_row_id,
            schedule_id=None,
            field_name='teacher',
            original_value=None,
            filled_value=assigned_name,
            source='Heuristic Reconstruction',
            reason='Assigned a whole-upload synthetic instructor placeholder because no exact teacher metadata was available',
        ))

    return changed


def _room_conflicts_with_raw_rows(
    db: Session,
    raw_rows: list[models.ManualScheduleRawRow],
    row: models.ManualScheduleRawRow,
    room: models.Room,
    day_values: list[str],
    start_time,
    end_time,
) -> bool:
    for other in raw_rows:
        if int(getattr(other, 'raw_row_id', 0) or 0) == int(getattr(row, 'raw_row_id', 0) or 0):
            continue
        other_room_value = str(getattr(other, 'room', '') or '').strip()
        if not other_room_value:
            continue
        other_room = _resolve_room(db, other_room_value)
        if other_room is None or int(other_room.room_id) != int(room.room_id):
            continue

        try:
            other_start = _parse_time_value(getattr(other, 'time_from', None))
            other_end = _parse_time_value(getattr(other, 'time_to', None))
        except Exception:
            continue

        other_days = _expand_day_value(getattr(other, 'day', None))
        for day_value in day_values:
            if day_value not in other_days:
                continue
            if _times_overlap_range(start_time, end_time, other_start, other_end):
                return True
    return False


def _pick_room_for_raw_row(
    db: Session,
    upload: models.ManualScheduleUpload,
    row: models.ManualScheduleRawRow,
    raw_rows: list[models.ManualScheduleRawRow],
    offering: Optional[models.CourseOffering],
    meeting_type: str,
    override_enlisted_count: Optional[int],
):
    try:
        start_time = _parse_time_value(getattr(row, 'time_from', None))
        end_time = _parse_time_value(getattr(row, 'time_to', None))
    except Exception:
        return None

    day_values = _expand_day_value(getattr(row, 'day', None))
    if not day_values:
        return None

    validator = ScheduleValidator(db)
    allowed_rooms = None
    preferred_rooms: set[int] = set()
    if offering is not None and getattr(offering, 'course_id', None) is not None:
        allowed_rooms, preferred_rooms = validator._get_course_room_policy(int(offering.course_id), meeting_type)

    def sort_key(room: models.Room):
        room_id = int(getattr(room, 'room_id', 0) or 0)
        preferred_rank = 0 if room_id in preferred_rooms else 1
        allowed_rank = 0 if allowed_rooms is None or room_id in allowed_rooms else 1
        code = str(getattr(room, 'room_code', '') or '').strip()
        return (allowed_rank, preferred_rank, code, room_id)

    rooms = db.query(models.Room).all()
    for room in sorted(rooms, key=sort_key):
        room_id = int(getattr(room, 'room_id', 0) or 0)
        if allowed_rooms is not None and room_id not in allowed_rooms:
            continue
        if meeting_type == 'lab' and not bool(getattr(room, 'is_lab', False)):
            continue
        if override_enlisted_count is not None and int(getattr(room, 'capacity', 0) or 0) < int(override_enlisted_count):
            continue
        if _room_conflicts_with_raw_rows(db, raw_rows, row, room, day_values, start_time, end_time):
            continue
        return room

    return None


def _attempt_heuristic_reconstruction(
    upload: models.ManualScheduleUpload,
    raw_rows: list[models.ManualScheduleRawRow],
    db: Session,
) -> bool:
    changed_any = False

    for _ in range(5):
        pass_changed = False
        for row in raw_rows:
            row_changed = False
            subject_code = str(getattr(row, 'subject_code', '') or '').strip()
            section = _normalize_section_value(getattr(row, 'section', None))
            if not subject_code or not section:
                continue

            offering = _resolve_upload_offering(db, upload, subject_code, section)
            meeting_type = 'lecture'
            try:
                start_time = _parse_time_value(getattr(row, 'time_from', None))
                end_time = _parse_time_value(getattr(row, 'time_to', None))
                meeting_type = _infer_meeting_type(getattr(row, 'lec_units', None), getattr(row, 'lab_units', None), start_time, end_time)
            except Exception:
                start_time = None
                end_time = None

            teacher_name = str(getattr(row, 'teacher', '') or '').strip()
            if not teacher_name:
                inferred_teacher = _find_teacher_from_raw_rows(raw_rows, row)
                if not inferred_teacher and offering is not None and getattr(offering, 'professor', None) is not None:
                    inferred_teacher = _format_professor_name(offering.professor)
                if not inferred_teacher and offering is not None:
                    eligible_ids = list(getattr(offering, 'eligible_professor_ids', []) or [])
                    if eligible_ids:
                        professor = db.query(models.Professor).filter(models.Professor.professor_id == int(eligible_ids[0])).first()
                        if professor is not None:
                            inferred_teacher = _format_professor_name(professor)
                if inferred_teacher:
                    row.teacher = inferred_teacher
                    changed_any = True
                    pass_changed = True
                    row_changed = True
                    db.add(models.ManualScheduleReconstructionLog(
                        upload_id=upload.upload_id,
                        raw_row_id=row.raw_row_id,
                        schedule_id=None,
                        field_name='teacher',
                        original_value=None,
                        filled_value=inferred_teacher,
                        source='Heuristic Reconstruction',
                        reason='Filled from matching upload rows or offering metadata',
                    ))

            room_value = str(getattr(row, 'room', '') or '').strip()
            if not room_value:
                chosen_room = _pick_room_for_raw_row(
                    db,
                    upload,
                    row,
                    raw_rows,
                    offering,
                    meeting_type,
                    _parse_optional_int(getattr(row, 'no_of_enlisted', None)),
                )
                if chosen_room is not None:
                    room_label = str(getattr(chosen_room, 'room_code', '') or getattr(chosen_room, 'room_name', '') or chosen_room.room_id)
                    row.room = room_label
                    changed_any = True
                    pass_changed = True
                    row_changed = True
                    db.add(models.ManualScheduleReconstructionLog(
                        upload_id=upload.upload_id,
                        raw_row_id=row.raw_row_id,
                        schedule_id=None,
                        field_name='room',
                        original_value=None,
                        filled_value=room_label,
                        source='Heuristic Reconstruction',
                        reason='Selected an available room from the current upload and room inventory',
                    ))

            missing = []
            if not getattr(row, 'subject_code', None): missing.append('Course Code')
            if not getattr(row, 'section', None): missing.append('Section')
            if not getattr(row, 'day', None): missing.append('Day')
            if not getattr(row, 'time_from', None): missing.append('Time From')
            if not getattr(row, 'time_to', None): missing.append('Time To')
            if not getattr(row, 'room', None): missing.append('Room')
            if not getattr(row, 'teacher', None): missing.append('Teacher')

            row.is_valid = len(missing) == 0
            row.validation_status = 'reconstructed' if row_changed and len(missing) == 0 else ('pass' if len(missing) == 0 else 'not_checkable')
            row.status_message = 'Heuristically reconstructed and ready for evaluation.' if len(missing) == 0 and row_changed else (f"Missing fields: {', '.join(missing)}" if missing else 'Row data complete. Pending full evaluation.')

        if not pass_changed and _assign_synthetic_teacher_placeholders(upload, raw_rows, db):
            changed_any = True
            pass_changed = True

        if not pass_changed:
            break

    if not changed_any:
        return False

    db.flush()

    stats = _raw_row_completeness_stats(raw_rows)
    upload.total_raw_rows = stats['total_rows']
    upload.completeness_score = (float(stats['complete_rows']) / float(stats['total_rows']) * 100.0) if stats['total_rows'] > 0 else 0.0

    if stats['total_rows'] > 0 and stats['complete_rows'] == stats['total_rows']:
        _evaluate_full_upload(upload, db)
    else:
        upload.evaluation_mode = 'partial'
        upload.validation_status = 'pending'
        upload.total_entries = 0
        upload.total_violations = 0
        upload.total_penalty_points = 0
        upload.error_summary = _build_partial_upload_summary(
            upload,
            raw_rows,
            prefix_lines=[
                'Python reconstruction filled what it could from the current upload and master data.',
                'Rows that still depend on pseudo or historical master data were kept inside the upload and were not written into the master tables.',
            ],
        )

    db.flush()
    return True


def _evaluate_full_upload(upload: models.ManualScheduleUpload, db: Session) -> None:
    raw_rows = db.query(models.ManualScheduleRawRow).filter(
        models.ManualScheduleRawRow.upload_id == upload.upload_id
    ).order_by(models.ManualScheduleRawRow.row_index.asc()).all()

    if not raw_rows:
        raise ValueError('No raw rows found for this upload.')

    stats = _raw_row_completeness_stats(raw_rows)
    upload.total_raw_rows = stats['total_rows']
    upload.completeness_score = (float(stats['complete_rows']) / float(stats['total_rows']) * 100.0) if stats['total_rows'] > 0 else 0.0

    if stats['complete_rows'] != stats['total_rows']:
        upload.evaluation_mode = 'partial'
        upload.validation_status = 'pending'
        upload.total_entries = 0
        upload.total_violations = 0
        upload.total_penalty_points = 0
        upload.error_summary = 'Upload remains in partial mode because some rows still have missing required fields.'
        db.flush()
        return

    needs_upload_local = False
    for row in raw_rows:
        subject_code = str(getattr(row, 'subject_code', '') or '').strip()
        section = _normalize_section_value(getattr(row, 'section', None))
        teacher_name = str(getattr(row, 'teacher', '') or '').strip()
        room_label = str(getattr(row, 'room', '') or '').strip()

        offering = _resolve_upload_offering(db, upload, subject_code, section)
        room = _resolve_room(db, room_label) if room_label else None
        professor = _resolve_professor_by_teacher_name(db, teacher_name) if teacher_name else None

        if offering is None or room is None or professor is None:
            needs_upload_local = True
            break

    if needs_upload_local:
        report = _compute_upload_local_report(upload, raw_rows, db)
        upload.evaluation_mode = 'full'
        upload.validation_status = str(report['validation_status'])
        upload.total_entries = int(report['total_entries'])
        upload.total_violations = int(report['total_violations'])
        upload.total_penalty_points = int(report['total_penalty_points'])
        upload.error_summary = str(report['summary_text'])
        for row in raw_rows:
            row.validation_status = 'pass' if bool(getattr(row, 'is_valid', False)) else 'not_checkable'
            if bool(getattr(row, 'is_valid', False)):
                row.status_message = 'Fully evaluated with upload-local offering reconstruction.'
        db.flush()
        return

    _clear_upload_evaluation(upload.upload_id, db)

    validator = ScheduleValidator(db)
    total_violations = 0
    total_penalty = 0
    total_entries = 0
    hard_violation_count = 0
    pay_units_by_offering: dict[int, int] = {}
    processing_errors: list[str] = []
    hard_violation_details: list[str] = []
    schedule_context_by_id: dict[int, str] = {}

    for row in raw_rows:
        program_value = getattr(row, 'program', None)
        year_level_value = _parse_year_level_value(getattr(row, 'year_level', None))
        subject_code = str(getattr(row, 'subject_code', '') or '').strip()
        section = _normalize_section_value(getattr(row, 'section', None))
        subject_title = str(getattr(row, 'subject_title', '') or '').strip()
        room_label = str(getattr(row, 'room', '') or '').strip()
        teacher_name = str(getattr(row, 'teacher', '') or '').strip()
        day_values = _expand_day_value(getattr(row, 'day', None))

        try:
            start_time = _parse_time_value(getattr(row, 'time_from', None))
            end_time = _parse_time_value(getattr(row, 'time_to', None))
        except Exception as exc:
            processing_errors.append(f'Row {row.row_index}: invalid time values ({exc})')
            continue

        if not subject_code or not section or not day_values or not room_label or not teacher_name:
            processing_errors.append(f'Row {row.row_index}: row is incomplete and cannot be fully evaluated.')
            continue

        row_pay_units = _parse_pay_units_value(getattr(row, 'pay_units', None))
        if row_pay_units is None:
            row_pay_units = _derive_pay_units_from_lec_lab(getattr(row, 'lec_units', None), getattr(row, 'lab_units', None))
        override_enlisted_count = _parse_optional_int(getattr(row, 'no_of_enlisted', None))
        meeting_type = _infer_meeting_type(getattr(row, 'lec_units', None), getattr(row, 'lab_units', None), start_time, end_time)

        offering = _resolve_upload_offering(db, upload, subject_code, section)
        if offering is None:
            processing_errors.append(
                f'Row {row.row_index}: offering {subject_code} {section} does not exist in the current master data, so exact evaluation was skipped to avoid writing pseudo rows into the master tables.'
            )
            continue

        room = _resolve_room(db, room_label)
        if room is None:
            processing_errors.append(
                f"Row {row.row_index}: room '{room_label}' does not exist in the current master data, so exact evaluation was skipped."
            )
            continue

        professor = _resolve_professor_by_teacher_name(db, teacher_name)
        if professor is None:
            processing_errors.append(
                f"Row {row.row_index}: teacher '{teacher_name}' does not match a current professor record, so exact evaluation was skipped."
            )
            continue

        if row_pay_units is not None:
            existing = pay_units_by_offering.get(int(offering.offering_id))
            pay_units_by_offering[int(offering.offering_id)] = int(row_pay_units) if existing is None else max(int(existing), int(row_pay_units))

        first_schedule_id = None
        for day_value in day_values:
            timeslot = db.query(models.Timeslot).filter(
                models.Timeslot.day_of_week == day_value,
                models.Timeslot.start_time == start_time,
                models.Timeslot.end_time == end_time,
            ).first()

            snapshot = get_offering_snapshot(offering)
            snapshot['professor_id_snapshot'] = int(professor.professor_id)
            professor_name = f"{str(getattr(professor, 'last_name', '') or '').strip()}, {str(getattr(professor, 'first_name', '') or '').strip()}".strip(', ').strip()
            snapshot['professor_name_snapshot'] = professor_name or teacher_name
            snapshot['course_code_snapshot'] = str(subject_code or snapshot.get('course_code_snapshot') or '').strip() or None
            snapshot['course_name_snapshot'] = str(subject_title or snapshot.get('course_name_snapshot') or '').strip() or None
            snapshot['section_id_snapshot'] = str(section or snapshot.get('section_id_snapshot') or '').strip() or None

            schedule = models.GeneratedSchedule(
                offering_id=offering.offering_id,
                **snapshot,
                room_id=room.room_id,
                day_of_week=day_value,
                start_time=start_time,
                end_time=end_time,
                timeslot_id=timeslot.timeslot_id if timeslot is not None else None,
                meeting_type=meeting_type,
                meeting_instance=1,
                schedule_source='manual',
                upload_id=upload.upload_id,
            )
            db.add(schedule)
            db.flush()

            schedule_context_by_id[int(schedule.schedule_id)] = f'Row {row.row_index} ({subject_code} {section} {day_value})'

            if first_schedule_id is None:
                first_schedule_id = int(schedule.schedule_id)

            validation_result = validator.validate_schedule_entry(
                offering.offering_id,
                room.room_id,
                day_value,
                start_time,
                end_time,
                timeslot.timeslot_id if timeslot is not None else None,
                meeting_type,
                upload_id=upload.upload_id,
                exclude_schedule_id=schedule.schedule_id,
                override_professor_id=int(professor.professor_id),
                override_enlisted_count=override_enlisted_count,
            )

            schedule_violation_count = 0
            for bucket in ('violations', 'warnings'):
                for entry in validation_result.get(bucket, []):
                    rule_code = entry.get('rule_code') if isinstance(entry, dict) else None
                    message = entry.get('message') if isinstance(entry, dict) else str(entry)
                    if not rule_code:
                        continue
                    rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rule_code).first()
                    if not rule:
                        continue
                    is_hard = _is_hard_rule(rule, rule_code)
                    db.add(models.ScheduleViolation(
                        schedule_id=schedule.schedule_id,
                        rule_id=rule.rule_id,
                        violation_details=message or '',
                    ))
                    total_violations += 1
                    total_penalty += int(rule.penalty_points or 0)
                    if is_hard:
                        hard_violation_count += 1
                        hard_violation_details.append(f'{schedule_context_by_id[int(schedule.schedule_id)]}: {rule_code} {message or "Hard constraint violation."}'.strip())
                    schedule_violation_count += 1
            schedule.soft_violation_count = schedule_violation_count
            total_entries += 1

        row.generated_schedule_id = first_schedule_id
        row.validation_status = 'pass'
        row.status_message = 'Fully evaluated from uploaded data without changing master data.'

    if processing_errors:
        upload.evaluation_mode = 'partial'
        upload.validation_status = 'invalid'
        upload.total_entries = 0
        upload.total_violations = 0
        upload.total_penalty_points = 0
        upload.error_summary = '\n'.join(['Complete upload could not be evaluated:'] + processing_errors)
        _clear_upload_evaluation(upload.upload_id, db)
        db.flush()
        return

    run_level = validator.validate_upload_constraints(
        upload.upload_id,
        pay_units_by_offering=pay_units_by_offering,
        include_sc2=True,
    )
    for rec in run_level:
        try:
            schedule_id = int(rec.get('schedule_id'))
        except Exception:
            continue
        rule_code = str(rec.get('rule_code') or '').strip()
        message = str(rec.get('message') or '').strip()
        if not rule_code:
            continue
        rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rule_code).first()
        if not rule:
            continue
        is_hard = _is_hard_rule(rule, rule_code)
        db.add(models.ScheduleViolation(
            schedule_id=schedule_id,
            rule_id=rule.rule_id,
            violation_details=message,
        ))
        total_violations += 1
        total_penalty += int(rule.penalty_points or 0)
        if is_hard:
            hard_violation_count += 1
            context = schedule_context_by_id.get(schedule_id, f'Schedule {schedule_id}')
            hard_violation_details.append(f'{context}: {rule_code} {message or "Hard constraint violation."}'.strip())
        schedule = db.query(models.GeneratedSchedule).filter(models.GeneratedSchedule.schedule_id == schedule_id).first()
        if schedule is not None:
            schedule.soft_violation_count = int(getattr(schedule, 'soft_violation_count', 0) or 0) + 1

    if hard_violation_count > 0:
        upload.evaluation_mode = 'full'
        upload.validation_status = 'invalid'
        upload.total_entries = total_entries
        upload.total_violations = total_violations
        upload.total_penalty_points = total_penalty
        upload.error_summary = _build_hard_violation_error_summary(
            upload,
            total_entries=total_entries,
            total_violations=total_violations,
            hard_violation_count=hard_violation_count,
            hard_violation_details=hard_violation_details,
        )
        db.flush()
        return

    upload.evaluation_mode = 'full'
    upload.validation_status = 'validated'
    upload.total_entries = total_entries
    upload.total_violations = total_violations
    upload.total_penalty_points = total_penalty
    upload.error_summary = '\n'.join([
        f'Uploaded {upload.total_raw_rows} raw rows. {upload.total_raw_rows} fully complete.',
        f'Completeness Score: {upload.completeness_score:.2f}%.',
        f'Full evaluation completed with {total_entries} generated schedule entries.',
        'Exact evaluation used only current master data; no upload-only professors, rooms, courses, or offerings were written back to the database.',
        f'Total violations: {total_violations}.',
    ])
    db.flush()

# ============================================================================
# MANUAL SCHEDULE UPLOAD
# ============================================================================

@router.post("/upload", response_model=schemas.ManualUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_manual_schedule(
    file: UploadFile = File(...),
    academic_year: int = Form(...),
    semester: int = Form(...),
    acceptable_data_diff_percent: float = Query(20.0, ge=0.0, le=100.0),
    uploaded_by: Optional[str] = Form(None),
    db: Session = Depends(get_db)
):
    """Upload a manual schedule file and store raw rows for partial evaluation."""
    
    # Validate file type
    if not file.filename.lower().endswith(('.csv', '.xlsx', '.xls')):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File must be CSV or Excel format"
        )
    
    upload = models.ManualScheduleUpload(
        filename=file.filename,
        uploaded_by=uploaded_by,
        academic_year=academic_year,
        semester=semester,
        evaluation_mode="partial",
        validation_status="pending"
    )
    db.add(upload)
    db.commit()
    db.refresh(upload)
    
    try:
        # Read file
        if file.filename.lower().endswith('.csv'):
            df = pd.read_csv(file.file)
        else:
            df = pd.read_excel(file.file)
        
        df = _canonicalize_manual_checker_headers(df)

        has_manual_checker_headers = all(col in df.columns for col in MANUAL_CHECKER_REQUIRED_HEADERS)
        has_legacy_headers = all(col in df.columns for col in LEGACY_REQUIRED_COLUMNS)

        if not has_manual_checker_headers and not has_legacy_headers:
            raise ValueError(
                "Invalid file headers. Expected either manual-checker headers "
                f"({', '.join(MANUAL_CHECKER_REQUIRED_HEADERS)}; optional: {', '.join(MANUAL_CHECKER_OPTIONAL_HEADERS)}) or legacy headers "
                f"({', '.join(LEGACY_REQUIRED_COLUMNS)})."
            )
        
        error_details = []
        rows_with_differences: set[int] = set()
        fully_complete_rows = 0

        def record_difference(row_index: int, message: str) -> None:
            rows_with_differences.add(int(row_index))
            error_details.append(message)
        
        for idx, row in df.iterrows():
            try:
                if has_manual_checker_headers:
                    raw_program = str(row.get('Program', '')).strip()
                    raw_year_level = str(row.get('Year Level', '')).strip()
                    raw_course_code = str(row.get('SUBJ_CODE', '')).strip()
                    raw_section = _normalize_section_value(row.get('SECTION')) or ''
                    raw_subject_title = str(row.get('SUBJECT_TITLE', '')).strip()
                    raw_room = str(row.get('ROOM', '')).strip()
                    raw_teacher = str(row.get('TEACHER', '')).strip()
                    raw_day = str(row.get('DAY', '')).strip()
                    raw_time_from = str(row.get('TIMEFROM', '')).strip()
                    raw_time_to = str(row.get('TIMETO', '')).strip()
                    raw_lec_units = str(row.get('LEC', '')).strip()
                    raw_lab_units = str(row.get('LAB', '')).strip()
                    raw_pay_units = str(row.get('PAY_UNITS', '')).strip()
                    raw_enlisted = str(row.get('NO_OF_ENLISTED', '')).strip()
                else:
                    raw_program = ''
                    raw_year_level = ''
                    raw_course_code = str(row.get('course_code', '')).strip()
                    raw_section = _normalize_section_value(row.get('section_id', 'A')) or ''
                    raw_subject_title = ''
                    raw_room = str(row.get('room_code', '')).strip()
                    raw_teacher = ''
                    raw_day = str(row.get('day_of_week', '')).strip()
                    raw_time_from = str(row.get('start_time', '')).strip()
                    raw_time_to = str(row.get('end_time', '')).strip()
                    raw_lec_units = ''
                    raw_lab_units = ''
                    raw_pay_units = ''
                    raw_enlisted = ''

                if str(raw_program).lower() == 'nan': raw_program = ''
                if str(raw_year_level).lower() == 'nan': raw_year_level = ''
                if str(raw_course_code).lower() == 'nan': raw_course_code = ''
                if str(raw_section).lower() == 'nan': raw_section = ''
                if str(raw_subject_title).lower() == 'nan': raw_subject_title = ''
                if str(raw_room).lower() == 'nan': raw_room = ''
                if str(raw_teacher).lower() == 'nan': raw_teacher = ''
                if str(raw_day).lower() == 'nan': raw_day = ''
                if str(raw_time_from).lower() == 'nan': raw_time_from = ''
                if str(raw_time_to).lower() == 'nan': raw_time_to = ''

                missing = []
                if not raw_course_code: missing.append('Course Code')
                if not raw_section: missing.append('Section')
                if not raw_day: missing.append('Day')
                if not raw_time_from: missing.append('Time From')
                if not raw_time_to: missing.append('Time To')
                if not raw_room: missing.append('Room')
                if not raw_teacher: missing.append('Teacher')

                is_complete = len(missing) == 0
                if is_complete:
                    fully_complete_rows += 1

                status_msg = (
                    f"Missing fields: {', '.join(missing)}"
                    if not is_complete
                    else 'Row data complete. Pending full evaluation.'
                )

                raw_row_entry = models.ManualScheduleRawRow(
                    upload_id=upload.upload_id,
                    program=raw_program or None,
                    year_level=raw_year_level or None,
                    subject_code=raw_course_code or None,
                    section=raw_section or None,
                    subject_title=raw_subject_title or None,
                    room=raw_room or None,
                    teacher=raw_teacher or None,
                    day=raw_day or None,
                    time_from=raw_time_from or None,
                    time_to=raw_time_to or None,
                    lec_units=raw_lec_units or None,
                    lab_units=raw_lab_units or None,
                    pay_units=raw_pay_units or None,
                    no_of_enlisted=raw_enlisted or None,
                    row_index=idx + 1,
                    is_valid=is_complete,
                    validation_status='pass' if is_complete else 'not_checkable',
                    status_message=status_msg,
                )
                db.add(raw_row_entry)

                if missing:
                    record_difference(idx + 1, f"Row {idx + 1}: {status_msg}")
                
            except Exception as e:
                record_difference(idx + 1, f"Row {idx + 1} Parsing Error: {str(e)}")
                continue
        db.commit()

        upload.total_raw_rows = len(df)
        upload.completeness_score = (float(fully_complete_rows) / float(len(df)) * 100.0) if len(df) > 0 else 0.0

        if fully_complete_rows == len(df) and len(df) > 0:
            _evaluate_full_upload(upload, db)
        else:
            upload.evaluation_mode = 'partial'
            upload.total_entries = 0
            upload.total_violations = 0
            upload.total_penalty_points = 0
            summary_header = [
                f"Uploaded {len(df)} raw rows. {fully_complete_rows} fully complete.",
                f"Completeness Score: {upload.completeness_score:.2f}%.",
            ]
            upload.validation_status = 'pending'
            upload.error_summary = '\n'.join(summary_header + (["", "Partial Validation Details:"] + error_details if error_details else []))
        db.commit()
        db.refresh(upload)

        return get_upload(upload.upload_id, db)
        
    except Exception as e:
        upload.validation_status = 'invalid'
        upload.error_summary = str(e)
        db.commit()
        
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File processing failed: {str(e)}"
        )


@router.get("/uploads/{upload_id}/completeness", response_model=schemas.ManualScheduleUploadCompletenessResponse)
def get_upload_completeness(upload_id: int, db: Session = Depends(get_db)):
    upload = db.query(models.ManualScheduleUpload).filter(
        models.ManualScheduleUpload.upload_id == upload_id
    ).first()

    if not upload:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Upload with id {upload_id} not found"
        )

    raw_rows = db.query(models.ManualScheduleRawRow).filter(
        models.ManualScheduleRawRow.upload_id == upload_id
    ).order_by(models.ManualScheduleRawRow.row_index.asc()).all()

    return _manual_upload_payload(upload, raw_rows=raw_rows)

@router.get("/uploads", response_model=List[schemas.ManualUploadResponse])
def list_uploads(
    academic_year: Optional[int] = Query(None),
    semester: Optional[int] = Query(None),
    validation_status: Optional[str] = Query(None),
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db)
):
    """Get all manual schedule uploads with optional filters"""
    query = db.query(models.ManualScheduleUpload)
    
    if academic_year is not None:
        query = query.filter(models.ManualScheduleUpload.academic_year == academic_year)
    
    if semester is not None:
        query = query.filter(models.ManualScheduleUpload.semester == semester)
    
    if validation_status:
        query = query.filter(models.ManualScheduleUpload.validation_status == validation_status)
    
    uploads = query.order_by(models.ManualScheduleUpload.upload_timestamp.desc()).offset(skip).limit(limit).all()

    upload_ids = [int(u.upload_id) for u in uploads if getattr(u, 'upload_id', None) is not None]
    hard_counts: dict[int, int] = {}
    soft_counts: dict[int, int] = {}
    generated_upload_ids: set[int] = set()

    if upload_ids:
        generated_upload_ids = {
            int(upload_id_value)
            for (upload_id_value,) in db.query(models.GeneratedSchedule.upload_id)
            .filter(models.GeneratedSchedule.upload_id.in_(upload_ids))
            .distinct()
            .all()
            if upload_id_value is not None
        }

        count_rows = (
            db.query(
                models.GeneratedSchedule.upload_id,
                models.ViolationRule.constraint_type,
                func.count(models.ScheduleViolation.violation_id),
            )
            .join(models.ScheduleViolation, models.ScheduleViolation.schedule_id == models.GeneratedSchedule.schedule_id)
            .join(models.ViolationRule, models.ViolationRule.rule_id == models.ScheduleViolation.rule_id)
            .filter(models.GeneratedSchedule.upload_id.in_(upload_ids))
            .group_by(models.GeneratedSchedule.upload_id, models.ViolationRule.constraint_type)
            .all()
        )

        for upload_id_value, constraint_type, count_value in count_rows:
            uid = int(upload_id_value)
            ctype = str(constraint_type or '').strip().lower()
            count_int = int(count_value or 0)
            if ctype == 'hard':
                hard_counts[uid] = hard_counts.get(uid, 0) + count_int
            else:
                soft_counts[uid] = soft_counts.get(uid, 0) + count_int

    payload = []
    for u in uploads:
        upload_id = int(getattr(u, 'upload_id', 0) or 0)
        if upload_id in generated_upload_ids:
            hard_count = int(hard_counts.get(upload_id, 0))
            soft_count = int(soft_counts.get(upload_id, 0))
        else:
            hard_count, soft_count, _local_report = _get_upload_counts_with_local_fallback(u, db)
        payload.append(_manual_upload_payload(
            u,
            hard_violation_count=int(hard_count),
            soft_violation_count=int(soft_count),
        ))

    return payload

@router.get("/uploads/{upload_id}", response_model=schemas.ManualUploadResponse)
def get_upload(upload_id: int, db: Session = Depends(get_db)):
    """Get details of a specific upload"""
    upload = db.query(models.ManualScheduleUpload).filter(
        models.ManualScheduleUpload.upload_id == upload_id
    ).first()
    
    if not upload:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Upload with id {upload_id} not found"
        )
    
    hard_count, soft_count, _local_report = _get_upload_counts_with_local_fallback(upload, db)

    return _manual_upload_payload(
        upload,
        hard_violation_count=int(hard_count),
        soft_violation_count=int(soft_count),
    )

@router.get("/uploads/{upload_id}/schedules", response_model=List[schemas.GeneratedScheduleResponse])
def get_upload_schedules(upload_id: int, db: Session = Depends(get_db)):
    """Get all schedules from a manual upload"""
    schedules = db.query(models.GeneratedSchedule).filter(
        models.GeneratedSchedule.upload_id == upload_id
    ).all()
    
    if not schedules:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No schedules found for upload {upload_id}"
        )
    
    return schedules

@router.get("/uploads/{upload_id}/violations")
def get_upload_violations(upload_id: int, db: Session = Depends(get_db)):
    """Get all violations from a manual upload"""
    upload = db.query(models.ManualScheduleUpload).filter(
        models.ManualScheduleUpload.upload_id == upload_id
    ).first()
    if not upload:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Upload with id {upload_id} not found"
        )

    schedules = (
        db.query(models.GeneratedSchedule)
        .options(joinedload(models.GeneratedSchedule.room), joinedload(models.GeneratedSchedule.offering))
        .filter(models.GeneratedSchedule.upload_id == upload_id)
        .all()
    )

    if not schedules:
        hard_count, soft_count, local_report = _get_upload_counts_with_local_fallback(upload, db, force_local_report=True)
        if local_report is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"No schedules found for upload {upload_id}"
            )

        return {
            'upload_id': upload_id,
            'total_violations': int(local_report['total_violations']),
            'total_penalty_points': int(local_report['total_penalty_points']),
            'metrics': local_report['metrics'],
            'summary': local_report['summary'],
            'violations': local_report['violations'],
            'hard_violation_count': int(hard_count),
            'soft_violation_count': int(soft_count),
        }
    
    all_violations = []
    total_penalty = 0
    summary_by_rule: dict[str, dict] = {}
    
    offering_id_to_display = _build_offering_id_to_display(schedules)
    room_id_to_display = _build_room_id_to_display(db)
    course_id_to_code = _build_course_id_to_code(db)

    for schedule in schedules:
        violations = db.query(models.ScheduleViolation).filter(
            models.ScheduleViolation.schedule_id == schedule.schedule_id
        ).all()
        
        for violation in violations:
            rule = violation.rule
            penalty = rule.penalty_points if rule else 0
            total_penalty += penalty

            rule_code = rule.rule_code if rule else None
            rule_name = rule.rule_name if rule else None
            constraint_type = rule.constraint_type if rule else 'hard'

            if rule_code:
                cur = summary_by_rule.get(rule_code)
                if not cur:
                    summary_by_rule[rule_code] = {
                        "rule_code": rule_code,
                        "rule_name": rule_name,
                        "constraint_type": constraint_type,
                        "count": 1,
                    }
                else:
                    cur["count"] = int(cur.get("count", 0)) + 1
            
            room_code = ''
            room_name = ''
            try:
                if getattr(schedule, 'room', None) is not None:
                    room_code = str(getattr(schedule.room, 'room_code', '') or '').strip()
                    room_name = str(getattr(schedule.room, 'room_name', '') or '').strip()
            except Exception:
                room_code = ''
                room_name = ''

            course_code = (getattr(schedule, "course_code_snapshot", None) or "")
            course_name = (getattr(schedule, "course_name_snapshot", None) or "")
            section_id = (getattr(schedule, "section_id_snapshot", None) or "")
            offering_display = ''
            try:
                offering_display = offering_id_to_display.get(int(getattr(schedule, 'offering_id')), '')
            except Exception:
                offering_display = ''

            all_violations.append({
                "violation_id": violation.violation_id,
                "schedule_id": schedule.schedule_id,
                "offering_id": schedule.offering_id,
                "rule_code": rule_code,
                "rule_name": rule_name,
                "constraint_type": constraint_type,
                "violation_details": violation.violation_details,
                "violation_details_human": _humanize_violation_details(
                    violation.violation_details,
                    offering_id_to_display=offering_id_to_display,
                    room_id_to_display=room_id_to_display,
                    course_id_to_code=course_id_to_code,
                ),
                "penalty_points": penalty
                ,"course_code": course_code,
                "course_name": course_name,
                "section_id": section_id,
                "course_offering": offering_display,
                "room_id": schedule.room_id,
                "room_code": room_code,
                "room_name": room_name,
                "day_of_week": schedule.day_of_week,
                "start_time": schedule.start_time,
                "end_time": schedule.end_time,
            })

    summary = sorted(
        list(summary_by_rule.values()),
        key=lambda x: (-int(x.get("count", 0)), str(x.get("rule_code", ""))),
    )

    hard_count, soft_count = _get_upload_violation_counts(db, upload_id)
    metrics = _compute_upload_metrics(
        db,
        upload,
        hard_violation_count=hard_count,
        soft_violation_count=soft_count,
    )
    
    return {
        "upload_id": upload_id,
        "total_violations": len(all_violations),
        "total_penalty_points": total_penalty,
        "metrics": metrics,
        "summary": summary,
        "violations": all_violations
    }


@router.get("/uploads/{upload_id}/download.csv")
def download_upload_csv(upload_id: int, db: Session = Depends(get_db)):
    upload = db.query(models.ManualScheduleUpload).filter(
        models.ManualScheduleUpload.upload_id == upload_id
    ).first()

    if not upload:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Upload with id {upload_id} not found"
        )

    raw_rows = db.query(models.ManualScheduleRawRow).filter(
        models.ManualScheduleRawRow.upload_id == upload_id
    ).order_by(models.ManualScheduleRawRow.row_index.asc()).all()

    content = _build_raw_rows_csv(raw_rows)
    filename_root = Path(str(getattr(upload, 'filename', 'manual_upload') or 'manual_upload')).stem
    return Response(
        content=content,
        media_type='text/csv',
        headers={
            'Content-Disposition': f'attachment; filename="{filename_root}_upload_{int(upload_id)}.csv"'
        },
    )

@router.delete("/uploads/{upload_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_upload(upload_id: int, db: Session = Depends(get_db)):
    """Delete a manual upload and all its schedules"""
    upload = db.query(models.ManualScheduleUpload).filter(
        models.ManualScheduleUpload.upload_id == upload_id
    ).first()
    
    if not upload:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Upload with id {upload_id} not found"
        )

    _clear_upload_evaluation(upload_id, db)
    db.flush()
    
    # Delete will cascade to schedules and violations
    db.delete(upload)
    db.commit()
    
    return None
