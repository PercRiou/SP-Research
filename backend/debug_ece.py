import sys
from app.database import SessionLocal
from app import models

def debug_ece():
    db = SessionLocal()
    try:
        print("--- Debugging ECE Department Data ---")
        
        # 1. Check Department
        dept = db.query(models.Department).filter_by(department_id="ECE").first()
        if not dept:
            print("CRITICAL: Department 'ECE' NOT FOUND in database!")
        else:
            print(f"Department found: {dept.department_code} - {dept.department_name}")

        # 2. Check CourseDepartment links
        links = db.query(models.CourseDepartment).filter_by(department_id="ECE").all()
        print(f"CourseDepartment links for ECE: {len(links)}")
        
        # 3. Check some courses
        if links:
            first_link = links[0]
            course = db.query(models.Course).get(first_link.course_id)
            print(f"Sample linked course: {course.course_code} (ID: {course.course_id})")
        else:
            print("WARNING: No courses linked to ECE department!")

        # 4. Check courses via API logic simulation
        # API gets CourseDepartment where department_id == 'ECE'
        # Then returns [cd.course for cd in course_departments]
        
        # 5. Check CPE as comparison
        cpe_links = db.query(models.CourseDepartment).filter_by(department_id="CPE").count()
        print(f"Comparison: CPE links count: {cpe_links}")

    except Exception as e:
        print(f"Error: {e}")
    finally:
        db.close()

if __name__ == "__main__":
    debug_ece()
