"""
Manual Schedule Upload and Validation API endpoints
"""
from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Query, Form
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
    'Program', 'Year Level', 'SUBJ_CODE', 'SECTION', 'SUBJECT_TITLE',
    'PAY_UNITS', 'LEC', 'LAB', 'DAY', 'TIMEFROM', 'TIMETO',
    'ROOM', 'TEACHER', 'NO_OF_ENLISTED'
]

MANUAL_CHECKER_HEADER_ALIASES = {
    'PROGRAM': 'Program',
    'YEARLEVEL': 'Year Level',
    'SUBJCODE': 'SUBJ_CODE',
    'SECTION': 'SECTION',
    'SUBJECTTITLE': 'SUBJECT_TITLE',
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
    if not text:
        return ''
    # Common registrar forms: GO11Am, GE21Af -> GO11, GE21
    match = re.match(r'^([A-Z]{2}\d{2})', text)
    if match:
        return match.group(1)
    return text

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
    """Upload and validate a manual schedule from CSV/Excel.

    Supported formats:
    1) Manual-checker CSV (preferred):
        Program, Year Level, SUBJ_CODE, SECTION, SUBJECT_TITLE, PAY_UNITS, LEC, LAB,
        DAY, TIMEFROM, TIMETO, ROOM, TEACHER, NO_OF_ENLISTED
    2) Legacy normalized format:
        course_code, professor_id, room_code, day_of_week, start_time, end_time, meeting_type
    """
    
    # Validate file type
    if not file.filename.lower().endswith(('.csv', '.xlsx', '.xls')):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File must be CSV or Excel format"
        )
    
    # Create upload record
    upload = models.ManualScheduleUpload(
        filename=file.filename,
        uploaded_by=uploaded_by,
        academic_year=academic_year,
        semester=semester,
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
                f"({', '.join(MANUAL_CHECKER_REQUIRED_HEADERS)}) or legacy headers "
                f"({', '.join(LEGACY_REQUIRED_COLUMNS)})."
            )
        
        # Process each row
        validator = ScheduleValidator(db)
        scorer = ViolationScorer(db)
        total_violations = 0
        total_penalty = 0
        error_details = []
        rows_with_differences: set[int] = set()
        pay_units_by_offering: dict[int, int] = {}
        teacher_pay_unit_rows: list[tuple[str, str, int]] = []

        def record_difference(row_index: int, message: str) -> None:
            rows_with_differences.add(int(row_index))
            error_details.append(message)
        
        for idx, row in df.iterrows():
            try:
                if has_manual_checker_headers:
                    course_code = str(row.get('SUBJ_CODE', '')).strip()
                    section_id = _normalize_section_value(row.get('SECTION')) or 'A'
                    room_code = str(row.get('ROOM', '')).strip()
                    teacher_name = str(row.get('TEACHER', '')).strip()
                    row_pay_units = _parse_pay_units_value(row.get('PAY_UNITS'))
                    if row_pay_units is None:
                        row_pay_units = _derive_pay_units_from_lec_lab(row.get('LEC'), row.get('LAB'))
                    days = _expand_day_value(row.get('DAY'))
                    start_time = _parse_time_value(row.get('TIMEFROM'))
                    end_time = _parse_time_value(row.get('TIMETO'))
                    mtype = _infer_meeting_type(row.get('LEC'), row.get('LAB'), start_time, end_time)

                    if row_pay_units is not None and teacher_name:
                        prof_for_sc2 = _resolve_professor_by_teacher_name(db, teacher_name)
                        if prof_for_sc2 is not None:
                            pid = int(prof_for_sc2.professor_id)
                            lname = str(getattr(prof_for_sc2, 'last_name', '') or '').strip()
                            fname = str(getattr(prof_for_sc2, 'first_name', '') or '').strip()
                            display_name = f"{lname}, {fname}".strip(', ').strip() or teacher_name
                            teacher_pay_unit_rows.append((f"PROF:{pid}", display_name, int(row_pay_units)))
                        else:
                            lname_key = _teacher_last_name_key(teacher_name)
                            if lname_key:
                                teacher_pay_unit_rows.append((f"LNAME:{lname_key}", teacher_name, int(row_pay_units)))
                            else:
                                teacher_pay_unit_rows.append((_normalize_text(teacher_name), teacher_name, int(row_pay_units)))
                else:
                    course_code = str(row.get('course_code', '')).strip()
                    section_id = _normalize_section_value(row.get('section_id', 'A')) or 'A'
                    room_code = str(row.get('room_code', '')).strip()
                    teacher_name = ''
                    row_pay_units = None
                    days = _expand_day_value(row.get('day_of_week'))
                    start_time = _parse_time_value(row.get('start_time'))
                    end_time = _parse_time_value(row.get('end_time'))
                    mtype = str(row.get('meeting_type', '')).strip().lower()

                if mtype not in {'lecture', 'lab'}:
                    record_difference(idx + 1, f"Row {idx + 1}: Invalid meeting type '{mtype}'. Must be 'lecture' or 'lab'.")
                    continue

                if not days:
                    record_difference(idx + 1, f"Row {idx + 1}: Invalid DAY/day_of_week value '{row.get('DAY') or row.get('day_of_week')}'.")
                    continue

                room = _resolve_room(db, room_code)
                if not room:
                    record_difference(idx + 1, f"Row {idx + 1}: Room '{room_code}' not found")
                    continue

                query = db.query(models.CourseOffering).join(
                    models.Course,
                    models.CourseOffering.course_id == models.Course.course_id,
                ).filter(
                    models.Course.course_code == course_code,
                    models.CourseOffering.section_id == section_id,
                    models.CourseOffering.academic_year == academic_year,
                    models.CourseOffering.semester == semester,
                )

                offerings = query.all()
                if not offerings:
                    # Fallback for uploads whose AY/semester does not match current seeded snapshot.
                    offerings = db.query(models.CourseOffering).join(
                        models.Course,
                        models.CourseOffering.course_id == models.Course.course_id,
                    ).filter(
                        models.Course.course_code == course_code,
                        models.CourseOffering.section_id == section_id,
                    ).order_by(
                        models.CourseOffering.academic_year.desc(),
                        models.CourseOffering.semester.desc(),
                        models.CourseOffering.offering_id.desc(),
                    ).all()
                if not offerings:
                    record_difference(idx + 1,
                        f"Row {idx + 1}: No offering found for course {course_code}, section {section_id}, AY {academic_year}, semester {semester}"
                    )
                    continue

                if teacher_name:
                    prof = _resolve_professor_by_teacher_name(db, teacher_name)
                    if prof:
                        teacher_matches = [o for o in offerings if int(getattr(o, 'professor_id', 0) or 0) == int(prof.professor_id)]
                        if teacher_matches:
                            offerings = teacher_matches

                offering = offerings[0]

                if row_pay_units is not None:
                    existing = pay_units_by_offering.get(int(offering.offering_id))
                    if existing is None:
                        pay_units_by_offering[int(offering.offering_id)] = int(row_pay_units)
                    else:
                        pay_units_by_offering[int(offering.offering_id)] = max(int(existing), int(row_pay_units))

                for day_value in days:
                    timeslot = db.query(models.Timeslot).filter(
                        models.Timeslot.day_of_week == day_value,
                        models.Timeslot.start_time == start_time,
                        models.Timeslot.end_time == end_time,
                    ).first()

                    if not timeslot:
                        record_difference(idx + 1,
                            f"Row {idx + 1}: Timeslot not found for {day_value} {start_time.strftime('%H:%M')}-{end_time.strftime('%H:%M')}"
                        )
                        continue

                    validation_result = validator.validate_schedule_entry(
                        offering.offering_id,
                        room.room_id,
                        day_value,
                        start_time,
                        end_time,
                        timeslot.timeslot_id,
                        mtype,
                        upload_id=upload.upload_id,
                    )

                    snapshot = get_offering_snapshot(offering)

                    schedule = models.GeneratedSchedule(
                        offering_id=offering.offering_id,
                        professor_id_snapshot=snapshot.get('professor_id_snapshot'),
                        professor_name_snapshot=snapshot.get('professor_name_snapshot'),
                        course_code_snapshot=snapshot.get('course_code_snapshot'),
                        course_name_snapshot=snapshot.get('course_name_snapshot'),
                        section_id_snapshot=snapshot.get('section_id_snapshot'),
                        room_id=room.room_id,
                        day_of_week=day_value,
                        start_time=start_time,
                        end_time=end_time,
                        timeslot_id=timeslot.timeslot_id,
                        meeting_type=mtype,
                        schedule_source='manual',
                        upload_id=upload.upload_id,
                    )
                    db.add(schedule)
                    db.commit()
                    db.refresh(schedule)

                    violation_count = 0
                    row_penalty = 0

                    for violation_entry in validation_result['violations']:
                        rule_code = violation_entry.get('rule_code') if isinstance(violation_entry, dict) else None
                        message = violation_entry.get('message') if isinstance(violation_entry, dict) else str(violation_entry)

                        rule = None
                        if rule_code:
                            rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rule_code).first()
                        if not rule:
                            rule = db.query(models.ViolationRule).filter(models.ViolationRule.constraint_type == 'hard').first()

                        if rule:
                            db.add(models.ScheduleViolation(
                                schedule_id=schedule.schedule_id,
                                rule_id=rule.rule_id,
                                violation_details=message or '',
                            ))
                            violation_count += 1
                            row_penalty += int(rule.penalty_points or 0)

                    for warning_entry in validation_result['warnings']:
                        rule_code = warning_entry.get('rule_code') if isinstance(warning_entry, dict) else None
                        message = warning_entry.get('message') if isinstance(warning_entry, dict) else str(warning_entry)

                        rule = None
                        if rule_code:
                            rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rule_code).first()
                        if not rule:
                            rule = db.query(models.ViolationRule).filter(models.ViolationRule.constraint_type == 'soft').first()

                        if rule:
                            db.add(models.ScheduleViolation(
                                schedule_id=schedule.schedule_id,
                                rule_id=rule.rule_id,
                                violation_details=message or '',
                            ))
                            violation_count += 1
                            row_penalty += int(rule.penalty_points or 0)

                    db.commit()

                    total_violations += violation_count
                    total_penalty += row_penalty
                    schedule.soft_violation_count = violation_count
                    db.commit()
                
            except Exception as e:
                record_difference(idx + 1, f"Row {idx + 1}: {str(e)}")
                continue
        
        # Run-level validations (whole uploaded schedule), comparable to solver run validation.
        teacher_units_by_professor: dict[str, dict[str, object]] = {}
        for normalized_name, display_name, pay_units in sorted(teacher_pay_unit_rows, key=lambda x: x[0]):
            bucket = teacher_units_by_professor.get(normalized_name)
            if bucket is None:
                bucket = {
                    'display_name': display_name,
                    'total_units': 0,
                }
                teacher_units_by_professor[normalized_name] = bucket
            bucket['total_units'] = int(bucket.get('total_units', 0) or 0) + int(pay_units)

        run_level = validator.validate_upload_constraints(
            upload.upload_id,
            pay_units_by_offering=pay_units_by_offering,
            include_sc2=False,
        )

        if teacher_units_by_professor:
            sc2_rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == 'SC2').first()
            if sc2_rule is None:
                sc2_rule = db.query(models.ViolationRule).filter(models.ViolationRule.constraint_type == 'soft').first()

            if sc2_rule is not None:
                for _normalized_name, payload in teacher_units_by_professor.items():
                    display_name = str(payload.get('display_name') or '').strip()
                    total_units = int(payload.get('total_units', 0) or 0)
                    if int(total_units) <= 27:
                        continue

                    prof = _resolve_professor_by_teacher_name(db, display_name) if display_name else None
                    professor_id = int(prof.professor_id) if prof is not None else None

                    rep_schedule = None
                    if professor_id is not None:
                        rep_schedule = (
                            db.query(models.GeneratedSchedule)
                            .join(models.CourseOffering, models.GeneratedSchedule.offering_id == models.CourseOffering.offering_id)
                            .filter(
                                models.GeneratedSchedule.upload_id == upload.upload_id,
                                models.CourseOffering.professor_id == int(professor_id),
                            )
                            .order_by(models.GeneratedSchedule.schedule_id.asc())
                            .first()
                        )
                    if rep_schedule is None:
                        rep_schedule = (
                            db.query(models.GeneratedSchedule)
                            .filter(models.GeneratedSchedule.upload_id == upload.upload_id)
                            .order_by(models.GeneratedSchedule.schedule_id.asc())
                            .first()
                        )
                    if rep_schedule is None:
                        continue

                    pname = display_name or 'Unknown'
                    if prof is not None:
                        lname = str(getattr(prof, 'last_name', '') or '').strip()
                        fname = str(getattr(prof, 'first_name', '') or '').strip()
                        pname = f"{lname}, {fname}".strip(', ').strip() or 'Unknown'

                    run_level.append({
                        'schedule_id': int(rep_schedule.schedule_id),
                        'rule_code': 'SC2',
                        'message': f"{pname} total teaching pay units {int(total_units)} exceeds 27 (from upload PAY_UNITS)",
                    })
        if run_level:
            for rec in run_level:
                try:
                    sid = int(rec.get('schedule_id'))
                except Exception:
                    continue
                rule_code = str(rec.get('rule_code') or '').strip() or None
                message = str(rec.get('message') or '').strip()

                rule = None
                if rule_code:
                    rule = db.query(models.ViolationRule).filter(models.ViolationRule.rule_code == rule_code).first()
                if not rule:
                    # Conservative default: treat missing codes as hard.
                    rule = db.query(models.ViolationRule).filter(models.ViolationRule.constraint_type == 'hard').first()

                if not rule:
                    continue

                sv = models.ScheduleViolation(
                    schedule_id=sid,
                    rule_id=rule.rule_id,
                    violation_details=message,
                )
                db.add(sv)
                total_violations += 1
                total_penalty += int(rule.penalty_points or 0)

                # Keep per-row count in sync (this column is used as a generic "violation count" in UI).
                try:
                    sched_row = db.query(models.GeneratedSchedule).filter(models.GeneratedSchedule.schedule_id == sid).first()
                    if sched_row is not None:
                        sched_row.soft_violation_count = int(getattr(sched_row, 'soft_violation_count', 0) or 0) + 1
                except Exception:
                    pass

            db.commit()

        # Update upload record
        upload.total_entries = len(df)
        upload.total_violations = total_violations
        upload.total_penalty_points = total_penalty
        total_rows = int(len(df) or 0)
        diff_rows = int(len(rows_with_differences))
        diff_percent = (float(diff_rows) / float(total_rows) * 100.0) if total_rows > 0 else 0.0
        within_threshold = diff_percent <= float(acceptable_data_diff_percent)

        summary_header = [
            f"Data difference rows: {diff_rows}/{total_rows} ({diff_percent:.2f}%).",
            f"Acceptable threshold: <= {float(acceptable_data_diff_percent):.2f}%.",
            f"Threshold result: {'within' if within_threshold else 'exceeds'} acceptable range.",
        ]

        upload.validation_status = 'validated'
        if error_details:
            upload.error_summary = '\n'.join(summary_header + ["", "Details:"] + error_details)
        else:
            upload.error_summary = '\n'.join(summary_header)
        db.commit()
        db.refresh(upload)
        
        return upload
        
    except Exception as e:
        upload.validation_status = 'invalid'
        upload.error_summary = str(e)
        db.commit()
        
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File processing failed: {str(e)}"
        )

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

    if upload_ids:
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
        uid = int(u.upload_id)
        payload.append({
            'upload_id': u.upload_id,
            'filename': u.filename,
            'uploaded_by': u.uploaded_by,
            'upload_timestamp': u.upload_timestamp,
            'academic_year': u.academic_year,
            'semester': u.semester,
            'total_entries': u.total_entries,
            'total_violations': u.total_violations,
            'total_penalty_points': u.total_penalty_points,
            'hard_violation_count': int(hard_counts.get(uid, 0)),
            'soft_violation_count': int(soft_counts.get(uid, 0)),
            'validation_status': u.validation_status,
            'error_summary': u.error_summary,
            'created_at': u.created_at,
        })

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
    
    count_rows = (
        db.query(
            models.ViolationRule.constraint_type,
            func.count(models.ScheduleViolation.violation_id),
        )
        .join(models.ScheduleViolation, models.ScheduleViolation.rule_id == models.ViolationRule.rule_id)
        .join(models.GeneratedSchedule, models.GeneratedSchedule.schedule_id == models.ScheduleViolation.schedule_id)
        .filter(models.GeneratedSchedule.upload_id == upload.upload_id)
        .group_by(models.ViolationRule.constraint_type)
        .all()
    )

    hard_count = 0
    soft_count = 0
    for constraint_type, count_value in count_rows:
        ctype = str(constraint_type or '').strip().lower()
        if ctype == 'hard':
            hard_count += int(count_value or 0)
        else:
            soft_count += int(count_value or 0)

    return {
        'upload_id': upload.upload_id,
        'filename': upload.filename,
        'uploaded_by': upload.uploaded_by,
        'upload_timestamp': upload.upload_timestamp,
        'academic_year': upload.academic_year,
        'semester': upload.semester,
        'total_entries': upload.total_entries,
        'total_violations': upload.total_violations,
        'total_penalty_points': upload.total_penalty_points,
        'hard_violation_count': int(hard_count),
        'soft_violation_count': int(soft_count),
        'validation_status': upload.validation_status,
        'error_summary': upload.error_summary,
        'created_at': upload.created_at,
    }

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
    schedules = (
        db.query(models.GeneratedSchedule)
        .options(joinedload(models.GeneratedSchedule.room), joinedload(models.GeneratedSchedule.offering))
        .filter(models.GeneratedSchedule.upload_id == upload_id)
        .all()
    )
    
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
    
    return {
        "upload_id": upload_id,
        "total_violations": len(all_violations),
        "total_penalty_points": total_penalty,
        "summary": summary,
        "violations": all_violations
    }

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
    
    # Delete will cascade to schedules and violations
    db.delete(upload)
    db.commit()
    
    return None
