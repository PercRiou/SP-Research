"""
Course Offerings API endpoints
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import List, Optional

from app.database import get_db
from app import models, schemas

router = APIRouter()

# ============================================================================
# COURSE_OFFERINGS
# ============================================================================

@router.get("", response_model=List[schemas.CourseOfferingResponse])
def list_course_offerings(
    skip: int = 0,
    limit: int = 100,
    academic_year: Optional[int] = Query(None),
    semester: Optional[int] = Query(None),
    course_id: Optional[int] = Query(None),
    professor_id: Optional[int] = Query(None),
    db: Session = Depends(get_db)
):
    """Get all course offerings with optional filters"""
    query = db.query(models.CourseOffering)
    
    if academic_year is not None:
        query = query.filter(models.CourseOffering.academic_year == academic_year)
    
    if semester is not None:
        query = query.filter(models.CourseOffering.semester == semester)
    
    if course_id is not None:
        query = query.filter(models.CourseOffering.course_id == course_id)
    
    if professor_id is not None:
        query = query.filter(models.CourseOffering.professor_id == professor_id)
    
    offerings = query.offset(skip).limit(limit).all()
    return offerings

@router.get("/{offering_id}", response_model=schemas.CourseOfferingResponse)
def get_course_offering(offering_id: int, db: Session = Depends(get_db)):
    """Get a specific course offering"""
    offering = db.query(models.CourseOffering).filter(
        models.CourseOffering.offering_id == offering_id
    ).first()
    
    if not offering:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Course offering with id {offering_id} not found"
        )
    
    return offering

@router.post("", response_model=schemas.CourseOfferingResponse, status_code=status.HTTP_201_CREATED)
def create_course_offering(offering: schemas.CourseOfferingCreate, db: Session = Depends(get_db)):
    """Create a new course offering"""
    # Verify all references exist
    course = db.query(models.Course).filter(models.Course.course_id == offering.course_id).first()
    if not course:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Course with id {offering.course_id} not found"
        )
    
    professor = None
    if offering.is_professor_locked and offering.professor_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="professor_id is required when is_professor_locked is true",
        )
    if offering.professor_id is not None:
        professor = db.query(models.Professor).filter(
            models.Professor.professor_id == offering.professor_id
        ).first()
        if not professor:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Professor with id {offering.professor_id} not found"
            )
    
    curriculum = db.query(models.CurriculumVersion).filter(
        models.CurriculumVersion.curriculum_version_id == offering.curriculum_version_id
    ).first()
    if not curriculum:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Curriculum version with id {offering.curriculum_version_id} not found"
        )

    # Enforce department-based mastery (minimal implementation):
    # - Professor must belong to a department that the course is mapped to (course_departments)
    # - Curriculum version's department must also match the course's mapped departments
    course_depts = db.query(models.CourseDepartment).filter(
        models.CourseDepartment.course_id == offering.course_id
    ).all()
    course_dept_ids = {cd.department_id for cd in course_depts}

    if course_dept_ids and professor is not None:
        if professor.department_id not in course_dept_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Professor {offering.professor_id} is not qualified to teach course {offering.course_id} "
                    f"(department mismatch)."
                ),
            )
        if curriculum.department_id not in course_dept_ids:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Curriculum version {offering.curriculum_version_id} does not match course {offering.course_id} "
                    f"(department mismatch)."
                ),
            )
    
    # Check for duplicate
    existing = db.query(models.CourseOffering).filter(
        models.CourseOffering.course_id == offering.course_id,
        models.CourseOffering.academic_year == offering.academic_year,
        models.CourseOffering.semester == offering.semester,
        models.CourseOffering.section_id == offering.section_id
    ).first()
    
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Course offering already exists"
        )
    
    db_offering = models.CourseOffering(**offering.dict())
    db.add(db_offering)
    db.commit()
    db.refresh(db_offering)
    
    return db_offering

@router.put("/{offering_id}", response_model=schemas.CourseOfferingResponse)
def update_course_offering(offering_id: int, offering: schemas.CourseOfferingUpdate,
                          db: Session = Depends(get_db)):
    """Update a course offering"""
    db_offering = db.query(models.CourseOffering).filter(
        models.CourseOffering.offering_id == offering_id
    ).first()
    
    if not db_offering:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Course offering with id {offering_id} not found"
        )
    
    update_data = offering.dict(exclude_unset=True)

    # Validate professor reference if being updated
    if "professor_id" in update_data and update_data["professor_id"] is not None:
        professor = db.query(models.Professor).filter(
            models.Professor.professor_id == update_data["professor_id"]
        ).first()
        if not professor:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Professor with id {update_data['professor_id']} not found"
            )

    # Enforce required professor_id when locking is enabled
    if "is_professor_locked" in update_data:
        new_locked = bool(update_data["is_professor_locked"])
        new_prof_id = update_data.get("professor_id", db_offering.professor_id)
        if new_locked and new_prof_id is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="professor_id is required when is_professor_locked is true",
            )
    for field, value in update_data.items():
        setattr(db_offering, field, value)
    
    db.add(db_offering)
    db.commit()
    db.refresh(db_offering)
    
    return db_offering

@router.delete("/{offering_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_course_offering(offering_id: int, db: Session = Depends(get_db)):
    """Delete a course offering (if no schedules)"""
    db_offering = db.query(models.CourseOffering).filter(
        models.CourseOffering.offering_id == offering_id
    ).first()
    
    if not db_offering:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Course offering with id {offering_id} not found"
        )
    
    # Check for references
    schedule_count = db.query(models.GeneratedSchedule).filter(
        models.GeneratedSchedule.offering_id == offering_id
    ).count()
    
    if schedule_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot delete offering with {schedule_count} schedule entries"
        )
    
    db.delete(db_offering)
    db.commit()
    
    return None

@router.get("/{offering_id}/schedules", response_model=List[schemas.GeneratedScheduleResponse])
def get_offering_schedules(offering_id: int, db: Session = Depends(get_db)):
    """Get all schedules for a course offering"""
    schedules = db.query(models.GeneratedSchedule).filter(
        models.GeneratedSchedule.offering_id == offering_id
    ).all()
    
    return schedules
