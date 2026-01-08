import sys
from app.database import SessionLocal
from app import models


def check_problem_size():
    db = SessionLocal()
    try:
        offerings = (
            db.query(models.CourseOffering)
            .filter(
                models.CourseOffering.academic_year == 2025,
                models.CourseOffering.semester == 1,
            )
            .count()
        )

        rooms = db.query(models.Room).count()
        lab_rooms = db.query(models.Room).filter(models.Room.is_lab == True).count()  # noqa: E712

        timeslots = db.query(models.Timeslot).filter(models.Timeslot.is_blocked == False).count()  # noqa: E712

        print(f"Problem Size for AY 2025 Sem 1:")
        print(f"  Offerings: {offerings}")
        print(f"  Rooms: {rooms} (Labs: {lab_rooms})")
        print(f"  Timeslots: {timeslots}")
        print(f"  Approx Search Space: {offerings} x {rooms} x {timeslots} = {offerings * rooms * timeslots}")

        # Count meetings (lecture + lab separately)
        meeting_count = 0
        for off in (
            db.query(models.CourseOffering)
            .filter(
                models.CourseOffering.academic_year == 2025,
                models.CourseOffering.semester == 1,
            )
            .all()
        ):
            if off.course:
                if (off.course.lecture_hours or 0) > 0:
                    meeting_count += 1
                if (off.course.lab_hours or 0) > 0:
                    meeting_count += 1
                if (off.course.lecture_hours or 0) == 0 and (off.course.lab_hours or 0) == 0:
                    meeting_count += 1  # Default to 1 meeting
        print(f"  Total Meetings: {meeting_count}")

    finally:
        db.close()


if __name__ == "__main__":
    check_problem_size()
