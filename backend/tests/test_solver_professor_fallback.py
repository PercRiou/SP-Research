from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.database import Base
from app.solvers.shared import build_professor_override_map


def _build_session():
    seen_index_names: set[str] = set()
    for table in Base.metadata.tables.values():
        for index in table.indexes:
            if not index.name:
                continue
            if index.name in seen_index_names:
                index.name = f"{table.name}_{index.name}"
            seen_index_names.add(index.name)

    engine = create_engine("sqlite:///:memory:")
    testing_session_local = sessionmaker(bind=engine)
    Base.metadata.create_all(bind=engine)
    return testing_session_local()


def test_build_professor_override_map_balances_same_candidate_pool():
    session = _build_session()
    try:
        session.add(models.Department(department_id="CE", department_code="CE", department_name="Civil Engineering"))
        session.flush()

        professor_1 = models.Professor(
            employee_id="P1",
            first_name="Alpha",
            last_name="One",
            department_id="CE",
            min_teaching_units=0,
            max_teaching_units=15,
        )
        professor_2 = models.Professor(
            employee_id="P2",
            first_name="Beta",
            last_name="Two",
            department_id="CE",
            min_teaching_units=0,
            max_teaching_units=15,
        )
        course_a = models.Course(
            course_code="CE101",
            course_name="Course A",
            year_level=1,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
        )
        course_b = models.Course(
            course_code="CE102",
            course_name="Course B",
            year_level=1,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
        )
        session.add_all([professor_1, professor_2, course_a, course_b])
        session.flush()

        offering_a = models.CourseOffering(
            course_id=course_a.course_id,
            professor_id=None,
            is_professor_locked=False,
            department_id="CE",
            academic_year=2025,
            semester=2,
            section_id="A",
        )
        offering_b = models.CourseOffering(
            course_id=course_b.course_id,
            professor_id=None,
            is_professor_locked=False,
            department_id="CE",
            academic_year=2025,
            semester=2,
            section_id="B",
        )
        session.add_all([offering_a, offering_b])
        session.flush()

        overrides, _ = build_professor_override_map([offering_a, offering_b], [professor_1, professor_2])

        assert overrides[int(offering_a.offering_id)] != overrides[int(offering_b.offering_id)]
    finally:
        session.close()


def test_build_professor_override_map_prefers_same_department_before_other_department():
    session = _build_session()
    try:
        session.add_all([
            models.Department(department_id="BIO", department_code="BIO", department_name="Biology"),
            models.Department(department_id="CE", department_code="CE", department_name="Civil Engineering"),
        ])
        session.flush()

        professor_other = models.Professor(
            employee_id="P1",
            first_name="Alpha",
            last_name="Other",
            department_id="CE",
            min_teaching_units=0,
            max_teaching_units=15,
        )
        professor_same = models.Professor(
            employee_id="P2",
            first_name="Beta",
            last_name="Same",
            department_id="BIO",
            min_teaching_units=0,
            max_teaching_units=15,
        )
        course = models.Course(
            course_code="BIO101",
            course_name="Biology",
            year_level=1,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
        )
        session.add_all([professor_other, professor_same, course])
        session.flush()

        offering = models.CourseOffering(
            course_id=course.course_id,
            professor_id=None,
            is_professor_locked=False,
            department_id="BIO",
            academic_year=2025,
            semester=2,
            section_id="A",
        )
        session.add(offering)
        session.flush()

        overrides, _ = build_professor_override_map([offering], [professor_other, professor_same])

        assert overrides[int(offering.offering_id)] == int(professor_same.professor_id)
    finally:
        session.close()