import os
from sqlalchemy import create_engine, text


def db_url() -> str:
    user = os.environ.get("DB_USER", "root")
    password = os.environ.get("DB_PASSWORD", "password")
    host = os.environ.get("DB_HOST", "127.0.0.1")
    port = os.environ.get("DB_PORT", "3307")
    name = os.environ.get("DB_NAME", "scheduling_system")
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{name}"


def main() -> None:
    course_id = int(os.environ.get("COURSE_ID", "59"))
    engine = create_engine(db_url())
    with engine.begin() as conn:
        course = conn.execute(
            text("SELECT course_id, course_code, course_name, lecture_hours, lab_hours FROM courses WHERE course_id=:cid"),
            {"cid": course_id},
        ).mappings().first()
        print("course:", dict(course) if course else None)
        offs = conn.execute(
            text(
                "SELECT offering_id, department_id, academic_year, semester, section_id "
                "FROM course_offerings WHERE course_id=:cid ORDER BY academic_year, semester, section_id"
            ),
            {"cid": course_id},
        ).mappings().all()
        print(f"offerings for course_id={course_id}: {len(offs)}")
        for o in offs:
            print(" -", dict(o))


if __name__ == "__main__":
    main()
