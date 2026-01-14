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
    codes = [
        "GEMT103",
        "QEMT103",
        "GEMT101",
        "QEMT101",
        "GEMT102",
        "QEMT102",
    ]
    with engine.begin() as conn:
        rows = conn.execute(
            text(
                "SELECT course_id, course_code, course_name FROM courses WHERE course_code IN :codes ORDER BY course_code"
            ),
            {"codes": tuple(codes)},
        ).mappings().all()
        print("found:")
        for r in rows:
            print(" -", dict(r))


if __name__ == "__main__":
    main()
