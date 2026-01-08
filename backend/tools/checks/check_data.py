import sys
from app.database import SessionLocal
from app import models
from sqlalchemy import func


def check_data_distribution():
    db = SessionLocal()
    try:
        print("Checking Course Offerings Distribution...")

        # Count offerings per department (via Course -> CourseDepartment)
        # CourseOffering -> Course -> CourseDepartment -> Department

        results = (
            db.query(
                models.Department.department_id,
                func.count(models.CourseOffering.offering_id),
            )
            .join(models.CourseDepartment, models.Department.department_id == models.CourseDepartment.department_id)
            .join(models.Course, models.CourseDepartment.course_id == models.Course.course_id)
            .join(models.CourseOffering, models.Course.course_id == models.CourseOffering.course_id)
            .filter(models.CourseDepartment.is_primary == True)  # noqa: E712
            .group_by(models.Department.department_id)
            .all()
        )

        print("\nOfferings per Department:")
        for dept_id, count in results:
            print(f"{dept_id}: {count}")

        # Check total offerings
        total = db.query(models.CourseOffering).count()
        print(f"\nTotal Offerings: {total}")

        # Check offerings by Academic Year
        by_year = (
            db.query(
                models.CourseOffering.academic_year,
                models.CourseOffering.semester,
                func.count(models.CourseOffering.offering_id),
            )
            .group_by(models.CourseOffering.academic_year, models.CourseOffering.semester)
            .all()
        )

        print("\nOfferings by Year/Semester:")
        for year, sem, count in by_year:
            print(f"AY {year} Sem {sem}: {count}")

    except Exception as e:
        print(f"Error: {e}")
    finally:
        db.close()


if __name__ == "__main__":
    check_data_distribution()
