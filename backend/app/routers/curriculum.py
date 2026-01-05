"""Deprecated curriculum API.

The project removed the curriculum_versions table and replaced it with a direct
CourseOffering.department_id foreign key.
"""

from fastapi import APIRouter, HTTPException, status

router = APIRouter()


@router.get("")
@router.get("/{_path:path}")
def _curriculum_removed(_path: str | None = None):
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail="Curriculum endpoints were removed; use CourseOffering.department_id instead.",
    )
