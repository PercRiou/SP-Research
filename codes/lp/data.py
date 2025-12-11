# Sample Data for Scheduling Problem
# This file contains the input data: courses, professors, rooms, timeslots

# Courses
courses = [
    {
        "id": "C001",
        "name": "Data Structures",
        "unit": 3,
        "duration": 6,  # hours per week
        "expected_students": 30,
        "is_lab": False,
        "req_room": "regular",
        "prof_lock": None,  # Fixed to specific professor (if any)
        "room_lock": None,  # Fixed to specific room (if any)
        "time_lock": None,  # Fixed to specific timeslot (if any)
    },
    {
        "id": "C002",
        "name": "Algorithms",
        "unit": 3,
        "duration": 6,
        "expected_students": 25,
        "is_lab": False,
        "req_room": "regular",
        "prof_lock": None,
        "room_lock": None,
        "time_lock": None,
    },
    {
        "id": "C003",
        "name": "Electronics Lab",
        "unit": 2,
        "duration": 3,
        "expected_students": 20,
        "is_lab": True,
        "req_room": "electronics",
        "prof_lock": None,
        "room_lock": None,
        "time_lock": None,
    },
]

# Professors
professors = [
    {
        "id": "P001",
        "name": "Engr. Pio",
        "department": "CS",
        "min_teach_unit": 6,
        "max_teach_unit": 27,
        "fixed_assign": ["C001", "C002"],  # Courses they can teach
        "time_unavail": [],  # Timeslots when unavailable
        "time_pref": ["T001", "T003", "T005"],  # Preferred timeslots
    },
    {
        "id": "P002",
        "name": "Engr. Owen",
        "department": "CS",
        "min_teach_unit": 6,
        "max_teach_unit": 27,
        "fixed_assign": ["C002", "C003"],
        "time_unavail": [],  # Unavailable Monday 11:00-13:00
        "time_pref": ["T002", "T004"],
    },
    {
        "id": "P003",
        "name": "Engr. Keanu",
        "department": "EE",
        "min_teach_unit": 6,
        "max_teach_unit": 27,
        "fixed_assign": ["C001", "C003"],
        "time_unavail": [],
        "time_pref": ["T001", "T003"],
    },
]

# Rooms
rooms = [
    {
        "id": "R001",
        "name": "Room A",
        "department": "CS",
        "capacity": 40,
        "is_lab": False,
        "type": "regular",
        "time_avail": ["T001", "T002", "T003", "T004", "T005"],
    },
    {
        "id": "R002",
        "name": "Room B",
        "department": "CS",
        "capacity": 35,
        "is_lab": False,
        "type": "regular",
        "time_avail": ["T001", "T002", "T003", "T004", "T005"],
    },
    {
        "id": "R003",
        "name": "Electronics Lab",
        "department": "EE",
        "capacity": 20,
        "is_lab": True,
        "type": "electronics",
        "time_avail": ["T001", "T003", "T005"],  # Limited availability for labs
    },
]

# Timeslots
timeslots = [
    {"id": "T001", "day": "Monday", "start_time": "09:00", "end_time": "11:00", "is_activity_period": False},
    {"id": "T002", "day": "Monday", "start_time": "11:00", "end_time": "13:00", "is_activity_period": False},
    {"id": "T003", "day": "Tuesday", "start_time": "09:00", "end_time": "11:00", "is_activity_period": False},
    {"id": "T004", "day": "Tuesday", "start_time": "11:00", "end_time": "13:00", "is_activity_period": False},
    {"id": "T005", "day": "Wednesday", "start_time": "09:00", "end_time": "11:00", "is_activity_period": False},
]
