from app.database import SessionLocal
from app import models
from sqlalchemy import func

def debug_room_allocation():
    db = SessionLocal()
    try:
        # Get the latest solver run to determine active semester
        latest_run = db.query(models.SolverRun).order_by(models.SolverRun.run_timestamp.desc()).first()
        if not latest_run:
            print("No solver runs found. using default year/sem.")
            academic_year = 2024
            semester = 1
        else:
            academic_year = latest_run.academic_year
            semester = latest_run.semester
            print(f"Analyzing for AY {academic_year} Semester {semester} (from latest run)")

        offerings = db.query(models.CourseOffering).filter(
            models.CourseOffering.academic_year == academic_year,
            models.CourseOffering.semester == semester
        ).all()
        
        rooms = db.query(models.Room).all()
        print(f"Found {len(offerings)} offerings and {len(rooms)} rooms.")
        
        # Pre-fetch course allowed rooms
        course_room_map = {}
        crs = db.query(models.CourseRoom).all()
        for cr in crs:
            course_room_map.setdefault((cr.course_id, cr.meeting_type), set()).add(cr.room_id)
            course_room_map.setdefault((cr.course_id, 'any'), set()).add(cr.room_id)

        issues_found = 0

        for off in offerings:
            course = off.course
            if not course:
                continue

            # Determine meeting types
            meeting_types = []
            if course.lecture_hours > 0 or course.pay_units > 0: # Simplified lecture check
                meeting_types.append("lecture")
            if course.lab_hours > 0:
                meeting_types.append("lab")

            for mtype in meeting_types:
                compatible_rooms = []
                reasons = {} # room_id -> reason for rejection

                # Check locked rooms
                locked_room_id = None
                if mtype == "lecture":
                    locked_room_id = off.locked_lecture_room_id
                elif mtype == "lab":
                    locked_room_id = off.locked_lab_room_id
                
                # Check allowed rooms
                allowed_room_ids = course_room_map.get((course.course_id, mtype))
                if not allowed_room_ids:
                     allowed_room_ids = course_room_map.get((course.course_id, "any"))

                for room in rooms:
                    # 1. Locked Room Check
                    if locked_room_id and room.room_id != locked_room_id:
                        reasons[room.room_id] = f"Locked to {locked_room_id}"
                        continue
                    
                    # 2. Lab Check
                    if mtype == "lab" and not room.is_lab:
                        reasons[room.room_id] = "Not a lab"
                        continue
                    
                    # 3. Capacity Check
                    if off.expected_student_count and room.capacity < off.expected_student_count:
                        reasons[room.room_id] = f"Capacity {room.capacity} < {off.expected_student_count}"
                        continue

                    # 4. Allowed Rooms Check
                    if allowed_room_ids and room.room_id not in allowed_room_ids:
                        reasons[room.room_id] = "Not in allowed rooms list"
                        continue

                    compatible_rooms.append(room)

                if not compatible_rooms:
                    issues_found += 1
                    print(f"\n[ISSUE] Offering {off.offering_id} ({course.course_code}) {mtype} has NO compatible rooms!")
                    print(f"  Expected Students: {off.expected_student_count}")
                    if locked_room_id:
                        print(f"  Locked Room ID: {locked_room_id}")
                    if allowed_room_ids:
                        print(f"  Restricted to Rooms: {allowed_room_ids}")
                    
                    # Sample reasons
                    sample_reasons = list(reasons.items())[:5]
                    print(f"  Sample Rejection Reasons: {sample_reasons}")
                
                elif len(compatible_rooms) < 3:
                     print(f"[WARNING] Offering {off.offering_id} ({course.course_code}) {mtype} has only {len(compatible_rooms)} compatible rooms.")

        if issues_found == 0:
            print("\nNo absolute room allocation failures found (all offerings have at least 1 compatible room).")
            print("Issues might be due to timeslot conflicts or global capacity.")

    finally:
        db.close()

if __name__ == "__main__":
    debug_room_allocation()
