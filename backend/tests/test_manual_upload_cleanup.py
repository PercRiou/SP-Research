from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app.database import Base
from app.routers.manual_upload import _cleanup_upload_only_master_records, _manual_upload_synthetic_tag


def test_cleanup_upload_only_master_records_removes_synthetic_entities_only():
    engine = create_engine('sqlite:///:memory:')
    TestingSessionLocal = sessionmaker(bind=engine)
    Base.metadata.create_all(bind=engine)

    session = TestingSessionLocal()
    try:
        department = models.Department(
            department_id='CPE',
            department_code='CPE',
            department_name='Computer Engineering',
        )
        session.add(department)
        session.flush()

        upload = models.ManualScheduleUpload(
            filename='sample.csv',
            academic_year=2025,
            semester=1,
        )
        session.add(upload)
        session.flush()

        synthetic_tag = _manual_upload_synthetic_tag(upload.upload_id)

        synthetic_professor = models.Professor(
            employee_id='MU1P1',
            first_name='Synthetic',
            last_name='Teacher',
            department_id=department.department_id,
            min_teaching_units=0,
            max_teaching_units=99,
            notes=f'{synthetic_tag}|teacher=Pseudo Teacher',
        )
        persistent_professor = models.Professor(
            employee_id='REAL1',
            first_name='Real',
            last_name='Teacher',
            department_id=department.department_id,
            min_teaching_units=0,
            max_teaching_units=99,
            notes='keep-me',
        )
        session.add_all([synthetic_professor, persistent_professor])
        session.flush()

        synthetic_room = models.Room(
            room_code='MU1R1',
            room_name='Synthetic Room',
            capacity=50,
            is_lab=False,
            notes=f'{synthetic_tag}|room=Pseudo Room',
        )
        persistent_room = models.Room(
            room_code='R101',
            room_name='Real Room',
            capacity=50,
            is_lab=False,
            notes='keep-me',
        )
        session.add_all([synthetic_room, persistent_room])
        session.flush()

        synthetic_course = models.Course(
            course_code='MU101',
            course_name='Synthetic Course',
            year_level=1,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
            description=f'{synthetic_tag}|subject_code=MU101',
        )
        persistent_course = models.Course(
            course_code='CPE101',
            course_name='Real Course',
            year_level=1,
            is_lab=False,
            units=3,
            pay_units=3,
            lecture_hours=3,
            lab_hours=0,
            description='keep-me',
        )
        session.add_all([synthetic_course, persistent_course])
        session.flush()

        synthetic_offering = models.CourseOffering(
            course_id=synthetic_course.course_id,
            professor_id=synthetic_professor.professor_id,
            is_professor_locked=True,
            department_id=department.department_id,
            academic_year=2025,
            semester=1,
            section_id='A',
            notes=f'{synthetic_tag}|section=A',
        )
        persistent_offering = models.CourseOffering(
            course_id=persistent_course.course_id,
            professor_id=persistent_professor.professor_id,
            is_professor_locked=True,
            department_id=department.department_id,
            academic_year=2025,
            semester=1,
            section_id='B',
            notes='keep-me',
        )
        session.add_all([synthetic_offering, persistent_offering])
        session.commit()

        _cleanup_upload_only_master_records(upload.upload_id, session)
        session.commit()

        assert session.query(models.Professor).filter(models.Professor.notes.like(f'{synthetic_tag}%')).count() == 0
        assert session.query(models.Room).filter(models.Room.notes.like(f'{synthetic_tag}%')).count() == 0
        assert session.query(models.Course).filter(models.Course.description.like(f'{synthetic_tag}%')).count() == 0
        assert session.query(models.CourseOffering).filter(models.CourseOffering.notes.like(f'{synthetic_tag}%')).count() == 0

        assert session.query(models.Professor).filter(models.Professor.employee_id == 'REAL1').count() == 1
        assert session.query(models.Room).filter(models.Room.room_code == 'R101').count() == 1
        assert session.query(models.Course).filter(models.Course.course_code == 'CPE101').count() == 1
        assert session.query(models.CourseOffering).filter(models.CourseOffering.section_id == 'B').count() == 1
    finally:
        session.close()