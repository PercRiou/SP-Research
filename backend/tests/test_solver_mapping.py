import pytest
from app.utils.solver_mapping import (
    get_course_code_from_item,
    get_room_code_from_item,
    parse_time_range,
    map_via_lookup,
)


def test_get_course_code_from_item():
    item = {'course_id': 'CS101', 'course_name': 'Intro'}
    assert get_course_code_from_item(item) == 'CS101'

    item = {'course': 'CS102'}
    assert get_course_code_from_item(item) == 'CS102'

    item = {'course_name': 'MATH101'}
    assert get_course_code_from_item(item) == 'MATH101'

    assert get_course_code_from_item({}) is None


def test_get_room_code_from_item():
    item = {'room_id': 'R001', 'room_name': 'D314'}
    assert get_room_code_from_item(item) == 'R001'

    item = {'room': 'D315'}
    assert get_room_code_from_item(item) == 'D315'

    item = {'room_name': 'Lab'}
    assert get_room_code_from_item(item) == 'Lab'

    assert get_room_code_from_item({}) is None


def test_parse_time_range():
    assert parse_time_range('09:00-11:00') == ('09:00', '11:00')
    assert parse_time_range('09:00 - 11:00') == ('09:00', '11:00')
    assert parse_time_range('invalid') == (None, None)
    assert parse_time_range(None) == (None, None)


def test_map_via_lookup():
    def lookup(x):
        return {'CS101': 'mapped_course'}.get(x)

    assert map_via_lookup('CS101', lookup) == 'mapped_course'
    assert map_via_lookup(None, lookup) is None
    assert map_via_lookup('UNKNOWN', lookup) is None
