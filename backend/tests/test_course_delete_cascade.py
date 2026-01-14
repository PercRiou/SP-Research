from app import models


def test_course_offering_course_fk_is_cascade():
    fk = next(iter(models.CourseOffering.__table__.c.course_id.foreign_keys))
    assert (fk.ondelete or "").upper() == "CASCADE"
