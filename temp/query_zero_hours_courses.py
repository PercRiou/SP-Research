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
        rows = conn.execute(
            text(
                "SELECT course_id, course_code, course_name, units, lecture_hours, lab_hours "
                "FROM courses "
                "WHERE units > 0 AND lecture_hours = 0 AND lab_hours = 0 "
                "ORDER BY course_code"
            )
        ).mappings().all()
        print(f"courses with 0 lec/0 lab but units>0: {len(rows)}")
        for r in rows[:100]:
            print(" -", dict(r))


if __name__ == "__main__":
    main()
