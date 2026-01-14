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
    engine = create_engine(db_url())
    with engine.begin() as conn:
        course = conn.execute(
            text(
                "SELECT course_id, course_code, course_name, units, lecture_hours, lab_hours "
                "FROM courses WHERE course_id=:id"
            ),
            {"id": 59},
        ).mappings().first()
        print("course:", dict(course) if course else None)

        offerings = conn.execute(
            text(
                "SELECT offering_id, course_id, department_id, academic_year, semester, section_id, professor_id "
                "FROM course_offerings "
                "WHERE course_id=:cid AND academic_year=:ay AND semester=:sem AND section_id=:sec"
            ),
            {"cid": 59, "ay": 2025, "sem": 1, "sec": "A"},
        ).mappings().all()
        print("existing offerings:")
        for o in offerings:
            print(" -", dict(o))


if __name__ == "__main__":
    main()
