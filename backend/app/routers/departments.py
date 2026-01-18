"""
Departments API endpoints
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List

from app.database import get_db
from app import models, schemas

router = APIRouter()

# ============================================================================
# DEPARTMENTS
# ============================================================================

@router.get("", response_model=List[schemas.DepartmentResponse])
def list_departments(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    """Get all departments with pagination"""
    departments = db.query(models.Department).offset(skip).limit(limit).all()
    return departments

@router.get("/{department_id}", response_model=schemas.DepartmentResponse)
def get_department(department_id: str, db: Session = Depends(get_db)):
    """Get a specific department"""
    department = db.query(models.Department).filter(
        models.Department.department_id == department_id
    ).first()
    
    if not department:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Department with id {department_id} not found"
        )
    
    return department

@router.post("", response_model=schemas.DepartmentResponse, status_code=status.HTTP_201_CREATED)
def create_department(department: schemas.DepartmentCreate, db: Session = Depends(get_db)):
    """Create a new department"""
    # Check for duplicate code
    existing = db.query(models.Department).filter(
        models.Department.department_code == department.department_code
    ).first()
    
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Department with code {department.department_code} already exists"
        )
    
    # department_id is the primary key and has no DB-side default in our schema.
    # Use the (unique) department_code as the identifier.
    db_department = models.Department(department_id=department.department_code, **department.dict())
    db.add(db_department)
    db.commit()
    db.refresh(db_department)
    
    return db_department

@router.put("/{department_id}", response_model=schemas.DepartmentResponse)
def update_department(department_id: str, department: schemas.DepartmentUpdate, 
                     db: Session = Depends(get_db)):
    """Update a department"""
    db_department = db.query(models.Department).filter(
        models.Department.department_id == department_id
    ).first()
    
    if not db_department:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Department with id {department_id} not found"
        )
    
    update_data = department.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(db_department, field, value)
    
    db.add(db_department)
    db.commit()
    db.refresh(db_department)
    
    return db_department

@router.delete("/{department_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_department(department_id: str, db: Session = Depends(get_db)):
    """Delete a department (if no references)"""
    db_department = db.query(models.Department).filter(
        models.Department.department_id == department_id
    ).first()
    
    if not db_department:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Department with id {department_id} not found"
        )
    
    # Check for references
    professor_count = db.query(models.Professor).filter(
        models.Professor.department_id == department_id
    ).count()
    
    if professor_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot delete department with {professor_count} professors"
        )
    
    db.delete(db_department)
    db.commit()
    
    return None

@router.get("/{department_id}/professors", response_model=List[schemas.ProfessorResponse])
def get_department_professors(department_id: str, db: Session = Depends(get_db)):
    """Get all professors in a department"""
    professors = db.query(models.Professor).filter(
        models.Professor.department_id == department_id
    ).all()
    
    if not professors:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No professors found for department {department_id}"
        )
    
    return professors

@router.get("/{department_id}/rooms", response_model=List[schemas.RoomResponse])
def get_department_rooms(department_id: str, db: Session = Depends(get_db)):
    """Get all rooms assigned to a department"""
    room_departments = db.query(models.RoomDepartment).filter(
        models.RoomDepartment.department_id == department_id
    ).all()
    
    rooms = [rd.room for rd in room_departments]
    return rooms

@router.get("/{department_id}/courses", response_model=List[schemas.CourseResponse])
def get_department_courses(department_id: str, db: Session = Depends(get_db)):
    """Get all courses offered by a department"""
    course_departments = db.query(models.CourseDepartment).filter(
        models.CourseDepartment.department_id == department_id
    ).all()
    
    courses = [cd.course for cd in course_departments]
    return courses
