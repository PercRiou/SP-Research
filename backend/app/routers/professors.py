"""
Professors API endpoints
"""
from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload
from typing import List, Optional

from app.database import get_db
from app import models, schemas
from app.utils.identity import normalize_employee_id

router = APIRouter()


def _normalize_department_membership(
    department_ids: Optional[List[str]],
    primary_department_id: Optional[str],
) -> tuple[List[str], str]:
    seen = set()
    ordered: List[str] = []

    if primary_department_id:
        seen.add(primary_department_id)
        ordered.append(primary_department_id)

    for department_id in department_ids or []:
        if department_id and department_id not in seen:
            seen.add(department_id)
            ordered.append(department_id)

    if not ordered:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one department is required",
        )

    return ordered, ordered[0]


def _validate_departments_exist(db: Session, department_ids: List[str]) -> None:
    existing_ids = {
        row[0]
        for row in db.query(models.Department.department_id)
        .filter(models.Department.department_id.in_(department_ids))
        .all()
    }
    missing = [department_id for department_id in department_ids if department_id not in existing_ids]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Department with id {missing[0]} not found",
        )


def _sync_professor_departments(
    db: Session,
    professor_id: int,
    department_ids: List[str],
    primary_department_id: str,
) -> None:
    db.query(models.ProfessorDepartment).filter(
        models.ProfessorDepartment.professor_id == professor_id
    ).delete(synchronize_session=False)

    for department_id in department_ids:
        db.add(
            models.ProfessorDepartment(
                professor_id=professor_id,
                department_id=department_id,
                is_primary=(department_id == primary_department_id),
            )
        )

# ============================================================================
# PROFESSORS
# ============================================================================

@router.get("", response_model=List[schemas.ProfessorResponse])
def list_professors(
    skip: int = 0,
    limit: int = 100,
    department_id: Optional[str] = Query(None),
    db: Session = Depends(get_db)
):
    """Get all professors with optional filters"""
    query = db.query(models.Professor).options(
        selectinload(models.Professor.professor_departments)
    )
    
    if department_id is not None:
        query = query.outerjoin(models.ProfessorDepartment).filter(
            or_(
                models.Professor.department_id == department_id,
                models.ProfessorDepartment.department_id == department_id,
            )
        ).distinct()
    
    professors = query.offset(skip).limit(limit).all()
    return professors


@router.get("/timeslot-constraints", response_model=List[schemas.ProfessorTimeslotResponse])
def list_professor_timeslot_constraints(
    department_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """List professor-timeslot constraints across all professors.

    Used by the frontend to display existing constraint data even before a specific professor is selected.
    Optionally filter by department_id.
    """
    query = db.query(models.ProfessorTimeslot)
    if department_id:
        query = query.join(models.Professor).outerjoin(models.ProfessorDepartment).filter(
            or_(
                models.Professor.department_id == department_id,
                models.ProfessorDepartment.department_id == department_id,
            )
        ).distinct()
    return query.all()

@router.get("/{professor_id}", response_model=schemas.ProfessorResponse)
def get_professor(professor_id: int, db: Session = Depends(get_db)):
    """Get a specific professor"""
    professor = db.query(models.Professor).options(
        selectinload(models.Professor.professor_departments)
    ).filter(
        models.Professor.professor_id == professor_id
    ).first()
    
    if not professor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Professor with id {professor_id} not found"
        )
    
    return professor

@router.post("", response_model=schemas.ProfessorResponse, status_code=status.HTTP_201_CREATED)
def create_professor(professor: schemas.ProfessorCreate, db: Session = Depends(get_db)):
    """Create a new professor"""
    employee_id = normalize_employee_id(professor.employee_id)
    if not employee_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="employee_id is required",
        )

    # Check for duplicate employee_id
    existing = db.query(models.Professor).filter(models.Professor.employee_id == employee_id).first()
    
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Professor with employee_id {employee_id} already exists"
        )
    
    requested_department_ids, primary_department_id = _normalize_department_membership(
        professor.department_ids,
        professor.department_id,
    )
    _validate_departments_exist(db, requested_department_ids)
    
    # Validate teaching units
    if professor.min_teaching_units > professor.max_teaching_units:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="min_teaching_units cannot exceed max_teaching_units"
        )
    
    data = professor.dict()
    data["employee_id"] = employee_id
    data["department_id"] = primary_department_id
    data.pop("department_ids", None)
    db_professor = models.Professor(**data)
    db.add(db_professor)
    db.flush()

    _sync_professor_departments(
        db,
        db_professor.professor_id,
        requested_department_ids,
        primary_department_id,
    )

    db.commit()
    db.refresh(db_professor)
    
    return db_professor

@router.put("/{professor_id}", response_model=schemas.ProfessorResponse)
def update_professor(professor_id: int, professor: schemas.ProfessorUpdate,
                    db: Session = Depends(get_db)):
    """Update a professor"""
    db_professor = db.query(models.Professor).filter(
        models.Professor.professor_id == professor_id
    ).first()
    
    if not db_professor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Professor with id {professor_id} not found"
        )
    
    update_data = professor.dict(exclude_unset=True)

    # Do not allow changing employee_id via update; this is the canonical identity.
    if "employee_id" in update_data:
        requested = normalize_employee_id(update_data.get("employee_id"))
        current = normalize_employee_id(db_professor.employee_id)
        if not requested:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="employee_id is required",
            )
        if requested != current:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="employee_id cannot be changed; merge/fix duplicates instead",
            )
        update_data.pop("employee_id", None)

    requested_department_ids = update_data.pop("department_ids", None)
    requested_primary_department_id = update_data.pop("department_id", None)

    if requested_department_ids is not None or requested_primary_department_id is not None:
        base_ids = requested_department_ids if requested_department_ids is not None else db_professor.department_ids
        final_department_ids, final_primary_department_id = _normalize_department_membership(
            base_ids,
            requested_primary_department_id or db_professor.department_id,
        )
        _validate_departments_exist(db, final_department_ids)

        db_professor.department_id = final_primary_department_id
        _sync_professor_departments(
            db,
            db_professor.professor_id,
            final_department_ids,
            final_primary_department_id,
        )
    
    # Validate teaching unit bounds after applying partial update semantics.
    next_min = int(update_data.get("min_teaching_units", db_professor.min_teaching_units))
    next_max = int(update_data.get("max_teaching_units", db_professor.max_teaching_units))
    if next_min > next_max:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="min_teaching_units cannot exceed max_teaching_units"
        )
    
    for field, value in update_data.items():
        setattr(db_professor, field, value)
    
    db.add(db_professor)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Professor update conflicted with existing data. Please refresh and retry.",
        )
    db.refresh(db_professor)
    
    return db_professor

@router.delete("/{professor_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_professor(professor_id: int, db: Session = Depends(get_db)):
    """Delete a professor (if no references)"""
    db_professor = db.query(models.Professor).filter(
        models.Professor.professor_id == professor_id
    ).first()
    
    if not db_professor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Professor with id {professor_id} not found"
        )
    
    # Check for references
    offering_count = db.query(models.CourseOffering).filter(
        models.CourseOffering.professor_id == professor_id
    ).count()
    
    if offering_count > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot delete professor with {offering_count} course offerings"
        )

    # A professor may still appear in the eligible-professor join table even when
    # not directly assigned to any offering. Those rows should not block deletion.
    db.query(models.CourseOfferingProfessor).filter(
        models.CourseOfferingProfessor.professor_id == professor_id
    ).delete(synchronize_session=False)
    
    db.delete(db_professor)
    db.commit()
    
    return None

@router.get("/{professor_id}/timeslots", response_model=List[schemas.ProfessorTimeslotResponse])
def get_professor_timeslots(professor_id: int, db: Session = Depends(get_db)):
    """Get all timeslot constraints for a professor"""
    professor = db.query(models.Professor).filter(
        models.Professor.professor_id == professor_id
    ).first()
    
    if not professor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Professor with id {professor_id} not found"
        )
    
    timeslots = db.query(models.ProfessorTimeslot).filter(
        models.ProfessorTimeslot.professor_id == professor_id
    ).all()
    
    return timeslots

@router.get("/{professor_id}/courses", response_model=List[schemas.CourseOfferingResponse])
def get_professor_courses(
    professor_id: int,
    academic_year: Optional[int] = Query(None),
    semester: Optional[int] = Query(None),
    db: Session = Depends(get_db)
):
    """Get all course offerings for a professor"""
    query = db.query(models.CourseOffering).filter(
        models.CourseOffering.professor_id == professor_id
    )
    
    if academic_year is not None:
        query = query.filter(models.CourseOffering.academic_year == academic_year)
    
    if semester is not None:
        query = query.filter(models.CourseOffering.semester == semester)
    
    offerings = query.all()
    
    if not offerings:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No course offerings found for professor {professor_id}"
        )
    
    return offerings

# ============================================================================
# PROFESSOR_TIMESLOTS
# ============================================================================

@router.post("/{professor_id}/timeslots", response_model=schemas.ProfessorTimeslotResponse,
            status_code=status.HTTP_201_CREATED)
def add_professor_timeslot(professor_id: int, timeslot: schemas.ProfessorTimeslotCreate,
                          db: Session = Depends(get_db)):
    """Add a timeslot constraint for a professor"""
    # Verify professor exists
    professor = db.query(models.Professor).filter(
        models.Professor.professor_id == professor_id
    ).first()
    
    if not professor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Professor with id {professor_id} not found"
        )
    
    # Verify timeslot exists
    ts = db.query(models.Timeslot).filter(
        models.Timeslot.timeslot_id == timeslot.timeslot_id
    ).first()
    
    if not ts:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Timeslot with id {timeslot.timeslot_id} not found"
        )
    
    # Check for duplicate
    existing = db.query(models.ProfessorTimeslot).filter(
        models.ProfessorTimeslot.professor_id == professor_id,
        models.ProfessorTimeslot.timeslot_id == timeslot.timeslot_id
    ).first()
    
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Constraint already exists for professor {professor_id} and timeslot {timeslot.timeslot_id}"
        )
    
    db_timeslot = models.ProfessorTimeslot(
        professor_id=professor_id,
        **timeslot.dict()
    )
    
    db.add(db_timeslot)
    db.commit()
    db.refresh(db_timeslot)
    
    return db_timeslot

@router.delete("/{professor_id}/timeslots/{timeslot_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_professor_timeslot(professor_id: int, timeslot_id: int, db: Session = Depends(get_db)):
    """Remove a timeslot constraint for a professor"""
    prof_timeslot = db.query(models.ProfessorTimeslot).filter(
        models.ProfessorTimeslot.professor_id == professor_id,
        models.ProfessorTimeslot.timeslot_id == timeslot_id
    ).first()
    
    if not prof_timeslot:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No constraint found for professor {professor_id} and timeslot {timeslot_id}"
        )
    
    db.delete(prof_timeslot)
    db.commit()
    
    return None

@router.put("/{professor_id}/timeslots/{timeslot_id}", response_model=schemas.ProfessorTimeslotResponse)
def update_professor_timeslot(professor_id: int, timeslot_id: int,
                             constraint: schemas.ProfessorTimeslotUpdate,
                             db: Session = Depends(get_db)):
    """Update a timeslot constraint for a professor"""
    prof_timeslot = db.query(models.ProfessorTimeslot).filter(
        models.ProfessorTimeslot.professor_id == professor_id,
        models.ProfessorTimeslot.timeslot_id == timeslot_id
    ).first()
    
    if not prof_timeslot:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No constraint found for professor {professor_id} and timeslot {timeslot_id}"
        )
    
    update_data = constraint.dict(exclude_unset=True)
    for field, value in update_data.items():
        setattr(prof_timeslot, field, value)
    
    db.add(prof_timeslot)
    db.commit()
    db.refresh(prof_timeslot)
    
    return prof_timeslot


@router.put("/{professor_id}/timeslots", response_model=List[schemas.ProfessorTimeslotResponse])
def bulk_sync_professor_timeslots(
    professor_id: int,
    payload: schemas.ProfessorTimeslotBulkRequest,
    db: Session = Depends(get_db),
):
    """Bulk create / update / delete timeslot constraints for a professor.

    Each item in *payload.items* declares the desired state for one timeslot.
    - constraint_type present  -> upsert the constraint
    - constraint_type is null  -> delete the constraint if it exists

    Returns the full list of constraints after applying all changes.
    """
    professor = db.query(models.Professor).filter(
        models.Professor.professor_id == professor_id,
    ).first()
    if not professor:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Professor with id {professor_id} not found",
        )

    # Fetch current constraints keyed by timeslot_id.
    existing_map: dict[int, models.ProfessorTimeslot] = {
        row.timeslot_id: row
        for row in db.query(models.ProfessorTimeslot).filter(
            models.ProfessorTimeslot.professor_id == professor_id,
        ).all()
    }

    for item in payload.items:
        current = existing_map.get(item.timeslot_id)

        if item.constraint_type is None:
            # Delete.
            if current:
                db.delete(current)
                del existing_map[item.timeslot_id]
            continue

        if current:
            # Update only if changed.
            if current.constraint_type != item.constraint_type:
                current.constraint_type = item.constraint_type
                db.add(current)
        else:
            # Verify the timeslot exists before creating.
            ts = db.query(models.Timeslot).filter(
                models.Timeslot.timeslot_id == item.timeslot_id,
            ).first()
            if not ts:
                continue  # Skip unknown timeslots silently.
            new_row = models.ProfessorTimeslot(
                professor_id=professor_id,
                timeslot_id=item.timeslot_id,
                constraint_type=item.constraint_type,
            )
            db.add(new_row)
            existing_map[item.timeslot_id] = new_row

    db.commit()

    # Return authoritative state.
    rows = db.query(models.ProfessorTimeslot).filter(
        models.ProfessorTimeslot.professor_id == professor_id,
    ).all()
    return rows
