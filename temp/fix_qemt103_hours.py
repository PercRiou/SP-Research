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
        before = conn.execute(
            text(
                "SELECT course_id, course_code, course_name, units, pay_units, lecture_hours, lab_hours "
                "FROM courses WHERE course_code='QEMT103'"
            )
        ).mappings().first()
        print("before:", dict(before) if before else None)
        if not before:
            raise SystemExit("QEMT103 not found")

        if int(before["lecture_hours"]) == 3 and int(before["lab_hours"]) == 0:
            print("Already correct; no update needed.")
            return

        # Update to match curriculum: 3-unit lecture course.
        conn.execute(
            text(
                "UPDATE courses SET lecture_hours=3, lab_hours=0, units=3, pay_units=3 WHERE course_code='QEMT103'"
            )
        )

        after = conn.execute(
            text(
                "SELECT course_id, course_code, course_name, units, pay_units, lecture_hours, lab_hours "
                "FROM courses WHERE course_code='QEMT103'"
            )
        ).mappings().first()
        print("after:", dict(after) if after else None)


if __name__ == "__main__":
    main()
