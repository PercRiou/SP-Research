"""
Curriculum versions API endpoints
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import date

from app.database import get_db
from app import models, schemas

router = APIRouter()

# ============================================================================
# CURRICULUM_VERSIONS
# ============================================================================

@router.get("", response_model=List[schemas.CurriculumVersionResponse])
def list_curriculum_versions(
    skip: int = 0,
    limit: int = 100,
        department_id: Optional[str] = Query(None),
    version_year: Optional[int] = Query(None),
    db: Session = Depends(get_db)
):
    """Get all curriculum versions with optional filters"""
    query = db.query(models.CurriculumVersion)
    
    if department_id is not None:
        query = query.filter(models.CurriculumVersion.department_id == department_id)
    
    if version_year is not None:
        query = query.filter(models.CurriculumVersion.version_year == version_year)
    
    versions = query.offset(skip).limit(limit).all()
    return versions

@router.get("/{curriculum_id}", response_model=schemas.CurriculumVersionResponse)
def get_curriculum_version(curriculum_id: int, db: Session = Depends(get_db)):
    """Get a specific curriculum version"""
    curriculum = db.query(models.CurriculumVersion).filter(
        models.CurriculumVersion.curriculum_version_id == curriculum_id
    ).first()
    
    if not curriculum:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Curriculum version with id {curriculum_id} not found"
        )
    
    return curriculum

@router.post("", response_model=schemas.CurriculumVersionResponse, status_code=status.HTTP_201_CREATED)
def create_curriculum_version(curriculum: schemas.CurriculumVersionCreate, db: Session = Depends(get_db)):
    """Create a new curriculum version"""
    # Verify department exists
    dept = db.query(models.Department).filter(
        models.Department.department_id == curriculum.department_id
    ).first()
    
    if not dept:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Department with id {curriculum.department_id} not found"
        )
    
    # Check for duplicate
    existing = db.query(models.CurriculumVersion).filter(
        models.CurriculumVersion.department_id == curriculum.department_id,
        models.CurriculumVersion.version_year == curriculum.version_year,
        models.CurriculumVersion.active_from == curriculum.active_from
    ).first()
    
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Curriculum version already exists"
        )
    
    db_curriculum = models.CurriculumVersion(**curriculum.dict())
    db.add(db_curriculum)
    db.commit()
    db.refresh(db_curriculum)
    
    return db_curriculum

@router.put("/{curriculum_id}", response_model=schemas.CurriculumVersionResponse)
def update_curriculum_version(curriculum_id: int, curriculum: schemas.CurriculumVersionUpdate,
                             db: Session = Depends(get_db)):
    """Update a curriculum version"""
    db_curriculum = db.query(models.CurriculumVersion).filter(
        models.CurriculumVersion.curriculum_version_id == curriculum_id
    ).first()
    
    if not db_curriculum:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Curriculum version with id {curriculum_id} not found"
        )
    
    update_data = curriculum.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(db_curriculum, field, value)
    
    db.add(db_curriculum)
    db.commit()
    db.refresh(db_curriculum)
    
    return db_curriculum

@router.delete("/{curriculum_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_curriculum_version(curriculum_id: int, db: Session = Depends(get_db)):
    """Delete a curriculum version (if not in use)"""
    db_curriculum = db.query(models.CurriculumVersion).filter(
        models.CurriculumVersion.curriculum_version_id == curriculum_id
    ).first()
    
    if not db_curriculum:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Curriculum version with id {curriculum_id} not found"
        )
    
    # Check for references
    offering_count = db.query(models.CourseOffering).filter(
        models.CourseOffering.curriculum_version_id == curriculum_id
    ).count()
    
    if offering_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot delete curriculum with {offering_count} course offerings"
        )
    
    db.delete(db_curriculum)
    db.commit()
    
    return None

@router.get("/{curriculum_id}/courses", response_model=List[schemas.CourseOfferingResponse])
def get_curriculum_courses(curriculum_id: int, db: Session = Depends(get_db)):
    """Get all courses in a curriculum version"""
    offerings = db.query(models.CourseOffering).filter(
        models.CourseOffering.curriculum_version_id == curriculum_id
    ).all()
    
    return offerings
