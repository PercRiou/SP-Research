"""
FastAPI main application with route setup
"""
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.orm import Session
import logging
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv(*args, **kwargs):  # type: ignore
        return False

from app.database import get_db, engine, Base
from app import models
from app.database import SessionLocal

logger = logging.getLogger(__name__)

try:
    backend_dir = Path(__file__).resolve().parents[1]
    candidates = [Path.cwd() / ".env", backend_dir / ".env"]
    for env_path in candidates:
        if env_path.exists():
            load_dotenv(env_path)
            break
    else:
        load_dotenv()
except Exception:
    load_dotenv()

# Initialize FastAPI app
app = FastAPI(
    title=os.getenv("API_TITLE", "Scheduling System API"),
    version=os.getenv("API_VERSION", "0.1.0"),
    description="Academic Scheduling System with Automatic Solver"
)

# Add CORS middleware
# Configure allowed origins from environment variable or use defaults
cors_origins_str = os.getenv("CORS_ORIGINS", "")
if cors_origins_str:
    # Parse comma-separated origins from environment
    cors_origins = [origin.strip() for origin in cors_origins_str.split(",") if origin.strip()]
else:
    # Development defaults - allow all origins
    cors_origins = ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================================
# HEALTH CHECK
# ============================================================================
@app.get("/health")
def health_check():
    """Health check endpoint"""
    return {"status": "ok"}

# ============================================================================
# ROOT ENDPOINT
# ============================================================================
@app.get("/")
def root():
    """API root endpoint"""
    return {
        "message": "Scheduling System API",
        "version": os.getenv("API_VERSION", "0.1.0"),
        "docs": "/docs"
    }

# ============================================================================
# ROUTE IMPORTS
# ============================================================================
from app.routers import (
    departments, professors, rooms, timeslots, courses,
    curriculum, offerings, violations, scheduler, manual_upload, schedules, custodians
)

# ============================================================================
# INCLUDE ROUTERS
# ============================================================================
app.include_router(departments.router, prefix="/api/departments", tags=["departments"])
app.include_router(professors.router, prefix="/api/professors", tags=["professors"])
app.include_router(custodians.router, prefix="/api/custodians", tags=["custodians"])
app.include_router(rooms.router, prefix="/api/rooms", tags=["rooms"])
app.include_router(timeslots.router, prefix="/api/timeslots", tags=["timeslots"])
app.include_router(courses.router, prefix="/api/courses", tags=["courses"])
app.include_router(curriculum.router, prefix="/api/curriculum", tags=["curriculum"])
app.include_router(offerings.router, prefix="/api/offerings", tags=["offerings"])
app.include_router(violations.router, prefix="/api/violations", tags=["violations"])
app.include_router(scheduler.router, prefix="/api/scheduler", tags=["scheduler"])
app.include_router(manual_upload.router, prefix="/api/manual-upload", tags=["manual_upload"])
app.include_router(schedules.router, prefix="/api/schedules", tags=["schedules"])


@app.on_event("startup")
def _ensure_schema_on_startup() -> None:
    """Best-effort schema patching for dev/test environments.

    Docker Compose initializes the DB from `database/schema.sql` only on first volume creation.
    When pulling new code with an existing MySQL volume, missing columns can cause runtime 500s.
    """
    db = SessionLocal()
    try:
        # Add course_offerings.curriculum_note if missing (introduced in 2025-12 updates).
        cnt = db.execute(
            text(
                """
                SELECT COUNT(*)
                FROM INFORMATION_SCHEMA.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'course_offerings'
                  AND COLUMN_NAME = 'curriculum_note'
                """
            )
        ).scalar_one()

        if int(cnt or 0) == 0:
            db.execute(text("ALTER TABLE course_offerings ADD COLUMN curriculum_note TEXT NULL"))
            db.commit()
            logger.info("Applied schema patch: added course_offerings.curriculum_note")
    except Exception as exc:
        db.rollback()
        logger.warning("Schema patch skipped/failed: %s", exc)
    finally:
        db.close()


@app.on_event("startup")
def _ensure_violation_rules_on_startup() -> None:
    """Upsert required violation rules so validators can always resolve HC*/SC* codes."""
    try:
        from ensure_violation_rules import REQUIRED_RULES  # type: ignore
    except Exception:
        return

    db = SessionLocal()
    try:
        for rule_data in REQUIRED_RULES:
            existing = (
                db.query(models.ViolationRule)
                .filter(models.ViolationRule.rule_code == rule_data["rule_code"])
                .first()
            )
            if existing:
                existing.rule_name = existing.rule_name or rule_data.get("rule_name")
                existing.constraint_type = existing.constraint_type or rule_data.get("constraint_type")
                existing.description = existing.description or rule_data.get("description")
                if existing.penalty_points is None:
                    existing.penalty_points = rule_data.get("penalty_points")
            else:
                db.add(models.ViolationRule(**rule_data))

        db.commit()
    except Exception as exc:
        # If the DB isn't up yet (or schema isn't applied), don't crash the whole API.
        try:
            db.rollback()
        except Exception:
            pass
        logger.warning("Skipping violation rule upsert on startup: %s", exc)
    finally:
        db.close()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
