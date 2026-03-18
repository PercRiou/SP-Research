from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.database import Base
from app.routers.professors import delete_professor
from fastapi import HTTPException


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


def test_delete_professor_removes_eligible_professor_rows():
    session = _build_session()
    try:
        department = models.Department(department_id="CPE", department_code="CPE", department_name="Computer Engineering")
        professor = models.Professor(
            employee_id="ECPEPRF99",
            first_name="Carlo Giovanni",
            last_name="Olivan",
            department_id="CPE",
            min_teaching_units=0,
            max_teaching_units=15,
        )
        course = models.Course(
            course_code="QECE004-ECE",
            course_name="Computer Networks 4",
            year_level=4,
            is_lab=True,
            units=6,
            pay_units=6,
            lecture_hours=3,
            lab_hours=3,
        )
        session.add_all([department, professor, course])
        session.flush()

        offering = models.CourseOffering(
            course_id=course.course_id,
            professor_id=None,
            is_professor_locked=False,
            department_id="CPE",
            academic_year=2025,
            semester=2,
            section_id="GE41",
        )
        session.add(offering)
        session.flush()

        eligible_row = models.CourseOfferingProfessor(
            offering_id=offering.offering_id,
            professor_id=professor.professor_id,
        )
        session.add(eligible_row)
        session.commit()

        delete_professor(professor.professor_id, session)

        assert session.query(models.Professor).filter(models.Professor.professor_id == professor.professor_id).first() is None
        assert session.query(models.CourseOfferingProfessor).filter(models.CourseOfferingProfessor.professor_id == professor.professor_id).count() == 0
    finally:
        session.close()


def test_delete_professor_rejects_direct_offering_assignment():
    session = _build_session()
    try:
        department = models.Department(department_id="CPE", department_code="CPE", department_name="Computer Engineering")
        professor = models.Professor(
            employee_id="ECPEPRF98",
            first_name="Assigned",
            last_name="Professor",
            department_id="CPE",
            min_teaching_units=0,
            max_teaching_units=15,
        )
        course = models.Course(
            course_code="CPE101",
            course_name="Intro",
            year_level=1,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
        )
        session.add_all([department, professor, course])
        session.flush()

        offering = models.CourseOffering(
            course_id=course.course_id,
            professor_id=professor.professor_id,
            is_professor_locked=True,
            department_id="CPE",
            academic_year=2025,
            semester=2,
            section_id="A",
        )
        session.add(offering)
        session.commit()

        try:
            delete_professor(professor.professor_id, session)
            assert False, "Expected delete_professor to raise HTTPException"
        except HTTPException as exc:
            assert exc.status_code == 409
    finally:
        session.close()