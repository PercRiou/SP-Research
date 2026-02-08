
import sys
import os

# Add backend directory to sys.path
sys.path.append(os.path.abspath("backend"))

from app.database import SessionLocal
from app import models

def check_meeting_types():
    db = SessionLocal()
    try:
        courses = db.query(models.Course).filter(models.Course.year_level.in_([3, 4])).all()
        print(f"Found {len(courses)} 3rd/4th year courses.")
        
        meeting_types = set()
        offering_ids = set()
        
        for c in courses:
            offerings = db.query(models.CourseOffering).filter(models.CourseOffering.course_id == c.course_id).all()
            for o in offerings:
                offering_ids.add(o.offering_id)
        
        if not offering_ids:
            print("No offerings found for these courses.")
            return

        print(f"Found {len(offering_ids)} offerings.")
        
        # Check seed data or existing schedules?
        # Actually meeting types are not in CourseOffering, they are in Timeslot requirements or generated schedules?
        # No, meeting_type is implicit in the solver logic based on "lecture_pattern" or "lab_pattern" properties of offering?
        # Or inferred from total hours?
        
        # In lp_solver.py, meeting types are specialized (lecture, lab, lecture_1, etc).
        # But the input to solver comes from offerings and their attributes.
        
        # Let's check generated schedules to see what meeting types were produced.
        schedules = db.query(models.GeneratedSchedule).filter(
            models.GeneratedSchedule.offering_id.in_(offering_ids)
        ).limit(100).all()
        
        for s in schedules:
            meeting_types.add(s.meeting_type)
            
        print("Meeting types found in schedules:", meeting_types)
        
    finally:
        db.close()

if __name__ == "__main__":
    check_meeting_types()
