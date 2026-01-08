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

from app.database import get_db
from app import models, schemas
from app.validators import ScheduleValidator, ViolationScorer
from app.solvers.shared import get_offering_snapshot

router = APIRouter()

UPLOAD_DIRECTORY = os.getenv("UPLOAD_DIRECTORY", "./uploads")
Path(UPLOAD_DIRECTORY).mkdir(exist_ok=True)

# ============================================================================
# MANUAL SCHEDULE UPLOAD
# ============================================================================

@router.post("/upload", response_model=schemas.ManualUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_manual_schedule(
    file: UploadFile = File(...),
    academic_year: int = Query(...),
    semester: int = Query(...),
    uploaded_by: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """
    Upload and validate a manual schedule from CSV/Excel.
    
    Expected file format with columns:
    - course_code (or course_id)
    - professor_id (or employee_id)
    - section_id
    - room_code (or room_id)
    - day_of_week (Monday, Tuesday, etc.)
    - start_time (HH:MM)
    - end_time (HH:MM)
    - meeting_type (lecture, lab)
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
        
        # Validate required columns
        required_columns = ['course_code', 'professor_id', 'room_code', 'day_of_week', 
                          'start_time', 'end_time', 'meeting_type']
        missing_columns = [col for col in required_columns if col not in df.columns]
        
        if missing_columns:
            raise ValueError(f"Missing required columns: {', '.join(missing_columns)}")
        
        # Process each row
        validator = ScheduleValidator(db)
        scorer = ViolationScorer(db)
        total_violations = 0
        total_penalty = 0
        error_details = []
        
        for idx, row in df.iterrows():
            try:
                mtype = str(row.get('meeting_type', '')).strip().lower()
                if mtype not in {'lecture', 'lab'}:
                    error_details.append(f"Row {idx}: Invalid meeting_type '{row.get('meeting_type')}'. Must be 'lecture' or 'lab'.")
                    continue

                # Resolve references
                course = db.query(models.Course).filter(
                    models.Course.course_code == row['course_code']
                ).first()
                
                if not course:
                    error_details.append(f"Row {idx}: Course {row['course_code']} not found")
                    continue
                
                professor = db.query(models.Professor).filter(
                    models.Professor.professor_id == row['professor_id']
                ).first()
                
                if not professor:
                    error_details.append(f"Row {idx}: Professor {row['professor_id']} not found")
                    continue
                
                room = db.query(models.Room).filter(
                    models.Room.room_code == row['room_code']
                ).first()
                
                if not room:
                    error_details.append(f"Row {idx}: Room {row['room_code']} not found")
                    continue
                
                # Find or create offering
                section_id = row.get('section_id', 'A')
                offering = db.query(models.CourseOffering).filter(
                    models.CourseOffering.course_id == course.course_id,
                    models.CourseOffering.professor_id == professor.professor_id,
                    models.CourseOffering.academic_year == academic_year,
                    models.CourseOffering.semester == semester,
                    models.CourseOffering.section_id == section_id
                ).first()
                
                if not offering:
                    error_details.append(f"Row {idx}: No offering for {course.course_code} with Prof {professor.professor_id}")
                    continue
                
                # Match timeslot if possible
                from datetime import time as time_type
                start_time = time_type.fromisoformat(row['start_time'])
                end_time = time_type.fromisoformat(row['end_time'])
                
                timeslot = db.query(models.Timeslot).filter(
                    models.Timeslot.day_of_week == row['day_of_week'],
                    models.Timeslot.start_time == start_time,
                    models.Timeslot.end_time == end_time
                ).first()
                
                # Validate schedule entry
                validation_result = validator.validate_schedule_entry(
                    offering.offering_id,
                    room.room_id,
                    row['day_of_week'],
                    start_time,
                    end_time,
                    timeslot.timeslot_id if timeslot else None,
                    mtype
                    ,upload_id=upload.upload_id
                )

                snapshot = get_offering_snapshot(offering)
                
                # Create schedule entry
                schedule = models.GeneratedSchedule(
                    offering_id=offering.offering_id,
                    professor_id_snapshot=snapshot.professor_id_snapshot,
                    professor_name_snapshot=snapshot.professor_name_snapshot,
                    course_code_snapshot=snapshot.course_code_snapshot,
                    course_name_snapshot=snapshot.course_name_snapshot,
                    section_id_snapshot=snapshot.section_id_snapshot,
                    room_id=room.room_id,
                    day_of_week=row['day_of_week'],
                    start_time=start_time,
                    end_time=end_time,
                    timeslot_id=timeslot.timeslot_id if timeslot else None,
                    meeting_type=mtype,
                    schedule_source='manual',
                    upload_id=upload.upload_id
                )
                db.add(schedule)
                db.commit()
                db.refresh(schedule)
                
                # Record violations
                violation_count = 0
                row_penalty = 0
                
                for violation_entry in validation_result['violations']:
                    # violation_entry expected as dict {rule_code, message}
                    rule_code = None
                    message = None
                    if isinstance(violation_entry, dict):
                        rule_code = violation_entry.get('rule_code')
                        message = violation_entry.get('message')
                    else:
                        message = str(violation_entry)

                    # Find matching rule by code, fallback to first hard rule
                    rule = None
                    if rule_code:
                        rule = db.query(models.ViolationRule).filter(
                            models.ViolationRule.rule_code == rule_code
                        ).first()
                    if not rule:
                        rule = db.query(models.ViolationRule).filter(
                            models.ViolationRule.constraint_type == 'hard'
                        ).first()

                    if rule:
                        sv = models.ScheduleViolation(
                            schedule_id=schedule.schedule_id,
                            rule_id=rule.rule_id,
                            violation_details=message or ''
                        )
                        db.add(sv)
                        violation_count += 1
                        row_penalty += rule.penalty_points
                
                for warning_entry in validation_result['warnings']:
                    # warning_entry expected as dict {rule_code, message}
                    rule_code = None
                    message = None
                    if isinstance(warning_entry, dict):
                        rule_code = warning_entry.get('rule_code')
                        message = warning_entry.get('message')
                    else:
                        message = str(warning_entry)

                    rule = None
                    if rule_code:
                        rule = db.query(models.ViolationRule).filter(
                            models.ViolationRule.rule_code == rule_code
                        ).first()
                    if not rule:
                        rule = db.query(models.ViolationRule).filter(
                            models.ViolationRule.constraint_type == 'soft'
                        ).first()

                    if rule:
                        sv = models.ScheduleViolation(
                            schedule_id=schedule.schedule_id,
                            rule_id=rule.rule_id,
                            violation_details=message or ''
                        )
                        db.add(sv)
                        violation_count += 1
                        row_penalty += rule.penalty_points
                
                db.commit()
                
                total_violations += violation_count
                total_penalty += row_penalty
                schedule.soft_violation_count = violation_count
                db.commit()
                
            except Exception as e:
                error_details.append(f"Row {idx}: {str(e)}")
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
        upload.validation_status = 'validated' if not error_details else 'invalid'
        upload.error_summary = '\n'.join(error_details) if error_details else None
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
    
    for schedule in schedules:
        violations = db.query(models.ScheduleViolation).filter(
            models.ScheduleViolation.schedule_id == schedule.schedule_id
        ).all()
        
        for violation in violations:
            rule = violation.rule
            penalty = rule.penalty_points if rule else 0
            total_penalty += penalty
            
            all_violations.append({
                "violation_id": violation.violation_id,
                "schedule_id": schedule.schedule_id,
                "rule_code": rule.rule_code if rule else None,
                "rule_name": rule.rule_name if rule else None,
                "constraint_type": rule.constraint_type if rule else None,
                "details": violation.violation_details,
                "penalty_points": penalty
            })
    
    return {
        "upload_id": upload_id,
        "total_violations": len(all_violations),
        "total_penalty_points": total_penalty,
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
