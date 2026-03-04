"""
Manual Schedule Upload and Validation API endpoints
"""
from fastapi import APIRouter, Depends, HTTPException, status, UploadFile, File, Query
from sqlalchemy.orm import Session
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

router = APIRouter()

UPLOAD_DIRECTORY = os.getenv("UPLOAD_DIRECTORY", "./uploads")
Path(UPLOAD_DIRECTORY).mkdir(exist_ok=True)

LEGACY_REQUIRED_COLUMNS = [
    'course_code', 'professor_id', 'room_code', 'day_of_week',
    'start_time', 'end_time', 'meeting_type'
]

MANUAL_CHECKER_HEADERS = [
    'Program', 'Year Level', 'SUBJ_CODE', 'SECTION', 'SUBJECT_TITLE',
    'UNITS', 'LEC', 'LAB', 'DAY', 'TIMEFROM', 'TIMETO',
    'ROOM', 'TEACHER', 'NO_OF_ENLISTED'
]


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


def _resolve_professor_by_teacher_name(db: Session, teacher_name: str) -> Optional[models.Professor]:
    normalized = _normalize_text(teacher_name)
    if not normalized:
        return None

    candidates = db.query(models.Professor).all()
    for prof in candidates:
        lname = str(getattr(prof, 'last_name', '') or '').strip()
        fname = str(getattr(prof, 'first_name', '') or '').strip()
        full1 = _normalize_text(f"{lname},{fname}")
        full2 = _normalize_text(f"{lname} {fname}")
        full3 = _normalize_text(f"{fname} {lname}")
        if normalized in {full1, full2, full3}:
            return prof
        if normalized.startswith(full1) or normalized.startswith(full2):
            return prof
    return None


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
    academic_year: int = Query(...),
    semester: int = Query(...),
    acceptable_data_diff_percent: float = Query(20.0, ge=0.0, le=100.0),
    uploaded_by: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """Upload and validate a manual schedule from CSV/Excel.

    Supported formats:
    1) Manual-checker CSV (preferred):
        Program, Year Level, SUBJ_CODE, SECTION, SUBJECT_TITLE, UNITS, LEC, LAB,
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
        
        has_manual_checker_headers = all(col in df.columns for col in MANUAL_CHECKER_HEADERS)
        has_legacy_headers = all(col in df.columns for col in LEGACY_REQUIRED_COLUMNS)

        if not has_manual_checker_headers and not has_legacy_headers:
            raise ValueError(
                "Invalid file headers. Expected either manual-checker headers "
                f"({', '.join(MANUAL_CHECKER_HEADERS)}) or legacy headers "
                f"({', '.join(LEGACY_REQUIRED_COLUMNS)})."
            )
        
        # Process each row
        validator = ScheduleValidator(db)
        scorer = ViolationScorer(db)
        total_violations = 0
        total_penalty = 0
        error_details = []
        rows_with_differences: set[int] = set()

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
                    days = _expand_day_value(row.get('DAY'))
                    start_time = _parse_time_value(row.get('TIMEFROM'))
                    end_time = _parse_time_value(row.get('TIMETO'))
                    mtype = _infer_meeting_type(row.get('LEC'), row.get('LAB'), start_time, end_time)
                else:
                    course_code = str(row.get('course_code', '')).strip()
                    section_id = _normalize_section_value(row.get('section_id', 'A')) or 'A'
                    room_code = str(row.get('room_code', '')).strip()
                    teacher_name = ''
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
        run_level = validator.validate_upload_constraints(upload.upload_id)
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
    return uploads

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
    
    return upload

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
    schedules = db.query(models.GeneratedSchedule).filter(
        models.GeneratedSchedule.upload_id == upload_id
    ).all()
    
    all_violations = []
    total_penalty = 0
    summary_by_rule: dict[str, dict] = {}
    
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
            constraint_type = rule.constraint_type if rule else None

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
            
            all_violations.append({
                "violation_id": violation.violation_id,
                "schedule_id": schedule.schedule_id,
                "rule_code": rule_code,
                "rule_name": rule_name,
                "constraint_type": constraint_type,
                "violation_details": violation.violation_details,
                "penalty_points": penalty
                ,"course_code": (getattr(schedule, "course_code_snapshot", None) or ""),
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
