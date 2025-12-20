"""
Schedule Viewing and Query API endpoints
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import and_
from typing import List, Optional

from app.database import get_db
from app import models, schemas
from app.validators import ViolationScorer

router = APIRouter()

# ============================================================================
# GENERATED_SCHEDULES - READ/QUERY ONLY
# ============================================================================

@router.get("", response_model=List[schemas.GeneratedScheduleResponse])
def list_schedules(
    skip: int = 0,
    limit: int = 100,
    academic_year: Optional[int] = Query(None),
    semester: Optional[int] = Query(None),
    schedule_source: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    """Get all generated schedules with optional filters"""
    query = db.query(models.GeneratedSchedule)
    
    if academic_year is not None or semester is not None:
        query = query.join(models.CourseOffering)
        if academic_year is not None:
            query = query.filter(models.CourseOffering.academic_year == academic_year)
        if semester is not None:
            query = query.filter(models.CourseOffering.semester == semester)
    
    if schedule_source:
        query = query.filter(models.GeneratedSchedule.schedule_source == schedule_source)
    
    schedules = query.offset(skip).limit(limit).all()
    return schedules

@router.get("/{schedule_id}", response_model=schemas.GeneratedScheduleResponse)
def get_schedule(schedule_id: int, db: Session = Depends(get_db)):
    """Get a specific schedule entry"""
    schedule = db.query(models.GeneratedSchedule).filter(
        models.GeneratedSchedule.schedule_id == schedule_id
    ).first()
    
    if not schedule:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Schedule with id {schedule_id} not found"
        )
    
    return schedule

@router.get("/{schedule_id}/violations", response_model=List[schemas.ScheduleViolationResponse])
def get_schedule_violations(schedule_id: int, db: Session = Depends(get_db)):
    """Get all violations for a schedule entry"""
    schedule = db.query(models.GeneratedSchedule).filter(
        models.GeneratedSchedule.schedule_id == schedule_id
    ).first()
    
    if not schedule:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Schedule with id {schedule_id} not found"
        )
    
    violations = db.query(models.ScheduleViolation).filter(
        models.ScheduleViolation.schedule_id == schedule_id
    ).all()
    
    return violations

# ============================================================================
# SCHEDULE QUERIES BY ENTITY
# ============================================================================

@router.get("/by-professor/{professor_id}", response_model=List[schemas.GeneratedScheduleResponse])
def get_professor_schedule(
    professor_id: int,
    academic_year: Optional[int] = Query(None),
    semester: Optional[int] = Query(None),
    db: Session = Depends(get_db)
):
    """Get schedule for a professor"""
    query = db.query(models.GeneratedSchedule).join(
        models.CourseOffering, models.GeneratedSchedule.offering_id == models.CourseOffering.offering_id
    ).filter(models.CourseOffering.professor_id == professor_id)
    
    if academic_year is not None:
        query = query.filter(models.CourseOffering.academic_year == academic_year)
    
    if semester is not None:
        query = query.filter(models.CourseOffering.semester == semester)
    
    schedules = query.all()
    
    if not schedules:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No schedules found for professor {professor_id}"
        )
    
    return schedules

@router.get("/by-room/{room_id}", response_model=List[schemas.GeneratedScheduleResponse])
def get_room_schedule(
    room_id: int,
    academic_year: Optional[int] = Query(None),
    semester: Optional[int] = Query(None),
    db: Session = Depends(get_db)
):
    """Get schedule for a room"""
    query = db.query(models.GeneratedSchedule).filter(
        models.GeneratedSchedule.room_id == room_id
    )
    
    if academic_year is not None or semester is not None:
        query = query.join(models.CourseOffering)
        if academic_year is not None:
            query = query.filter(models.CourseOffering.academic_year == academic_year)
        if semester is not None:
            query = query.filter(models.CourseOffering.semester == semester)
    
    schedules = query.all()
    
    if not schedules:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No schedules found for room {room_id}"
        )
    
    return schedules

@router.get("/by-course/{course_id}", response_model=List[schemas.GeneratedScheduleResponse])
def get_course_schedule(
    course_id: int,
    academic_year: Optional[int] = Query(None),
    semester: Optional[int] = Query(None),
    db: Session = Depends(get_db)
):
    """Get schedule for all offerings of a course"""
    query = db.query(models.GeneratedSchedule).join(
        models.CourseOffering, models.GeneratedSchedule.offering_id == models.CourseOffering.offering_id
    ).filter(models.CourseOffering.course_id == course_id)
    
    if academic_year is not None:
        query = query.filter(models.CourseOffering.academic_year == academic_year)
    
    if semester is not None:
        query = query.filter(models.CourseOffering.semester == semester)
    
    schedules = query.all()
    
    if not schedules:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No schedules found for course {course_id}"
        )
    
    return schedules

@router.get("/by-offering/{offering_id}", response_model=List[schemas.GeneratedScheduleResponse])
def get_offering_schedule(offering_id: int, db: Session = Depends(get_db)):
    """Get schedule for a specific course offering"""
    schedules = db.query(models.GeneratedSchedule).filter(
        models.GeneratedSchedule.offering_id == offering_id
    ).all()
    
    if not schedules:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No schedules found for offering {offering_id}"
        )
    
    return schedules

@router.get("/by-curriculum/{curriculum_id}", response_model=List[schemas.GeneratedScheduleResponse])
def get_curriculum_schedule(
    curriculum_id: int,
    academic_year: Optional[int] = Query(None),
    semester: Optional[int] = Query(None),
    db: Session = Depends(get_db)
):
    """Get schedule for all courses in a curriculum"""
    query = db.query(models.GeneratedSchedule).join(
        models.CourseOffering, models.GeneratedSchedule.offering_id == models.CourseOffering.offering_id
    ).filter(models.CourseOffering.curriculum_version_id == curriculum_id)
    
    if academic_year is not None:
        query = query.filter(models.CourseOffering.academic_year == academic_year)
    
    if semester is not None:
        query = query.filter(models.CourseOffering.semester == semester)
    
    schedules = query.all()
    
    if not schedules:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No schedules found for curriculum {curriculum_id}"
        )
    
    return schedules

# ============================================================================
# VIOLATION ANALYSIS
# ============================================================================

@router.get("/violations/by-schedule/{schedule_id}")
def get_schedule_violation_details(schedule_id: int, db: Session = Depends(get_db)):
    """Get detailed violation information for a schedule"""
    schedule = db.query(models.GeneratedSchedule).filter(
        models.GeneratedSchedule.schedule_id == schedule_id
    ).first()
    
    if not schedule:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Schedule with id {schedule_id} not found"
        )
    
    scorer = ViolationScorer(db)
    violations = db.query(models.ScheduleViolation).filter(
        models.ScheduleViolation.schedule_id == schedule_id
    ).all()
    
    violation_list = []
    total_penalty = 0
    
    for violation in violations:
        rule = violation.rule
        penalty = rule.penalty_points if rule else 0
        total_penalty += penalty
        
        violation_list.append({
            "violation_id": violation.violation_id,
            "rule_code": rule.rule_code if rule else None,
            "rule_name": rule.rule_name if rule else None,
            "constraint_type": rule.constraint_type if rule else None,
            "details": violation.violation_details,
            "penalty_points": penalty,
            "detected_at": violation.detected_at
        })
    
    return {
        "schedule_id": schedule_id,
        "violation_count": len(violation_list),
        "total_penalty_points": total_penalty,
        "violations": violation_list
    }

@router.get("/report/by-year-semester")
def get_schedule_report(
    academic_year: int,
    semester: int,
    db: Session = Depends(get_db)
):
    """Get comprehensive report for schedules in an academic year/semester"""
    schedules = db.query(models.GeneratedSchedule).join(
        models.CourseOffering, models.GeneratedSchedule.offering_id == models.CourseOffering.offering_id
    ).filter(
        and_(
            models.CourseOffering.academic_year == academic_year,
            models.CourseOffering.semester == semester
        )
    ).all()
    
    if not schedules:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No schedules found for {academic_year}-{semester}"
        )
    
    total_violations = 0
    total_hard_violations = 0
    total_soft_violations = 0
    total_penalty = 0
    
    for schedule in schedules:
        violations = db.query(models.ScheduleViolation).filter(
            models.ScheduleViolation.schedule_id == schedule.schedule_id
        ).all()
        
        total_violations += len(violations)
        
        for violation in violations:
            rule = violation.rule
            if rule:
                if rule.constraint_type == 'hard':
                    total_hard_violations += 1
                else:
                    total_soft_violations += 1
                total_penalty += rule.penalty_points
    
    return {
        "academic_year": academic_year,
        "semester": semester,
        "total_schedules": len(schedules),
        "total_violations": total_violations,
        "total_hard_violations": total_hard_violations,
        "total_soft_violations": total_soft_violations,
        "total_penalty_points": total_penalty
    }
