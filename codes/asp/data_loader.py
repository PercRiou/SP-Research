"""
Data loader for ASP scheduling
Load courses, professors, rooms, and timeslots from JSON/CSV files
This can be used to dynamically generate scheduling.lp content
"""

import json
import csv
import os


def load_courses_from_json(json_path):
    """Load courses from JSON file"""
    with open(json_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def load_courses_from_csv(csv_path):
    """Load courses from CSV file"""
    courses = []
    with open(csv_path, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            courses.append(row)
    return courses


def generate_lp_facts(courses, professors, rooms, timeslots):
    """
    Generate ASP facts from data
    
    Args:
        courses, professors, rooms, timeslots: lists of dicts
    
    Returns:
        str: ASP fact declarations
    """
    
    lp_facts = ""
    
    # Course facts
    lp_facts += "\n% Course facts\n"
    for course in courses:
        lp_facts += f"course({course['id']}).\n"
    
    lp_facts += "\n% Course information\n"
    for course in courses:
        units = course.get('units', 3)
        students = course.get('students', 30)
        is_lab = 1 if course.get('is_lab', False) else 0
        room_type = course.get('room_type', 'regular')
        lp_facts += f"course_info({course['id']}, \"{course['name']}\", {units}, {students}, {is_lab}, {room_type}).\n"
    
    # Professor facts
    lp_facts += "\n% Professor facts\n"
    for prof in professors:
        lp_facts += f"professor({prof['id']}).\n"
    
    lp_facts += "\n% Professor information\n"
    for prof in professors:
        min_units = prof.get('min_units', 6)
        max_units = prof.get('max_units', 27)
        lp_facts += f"professor_info({prof['id']}, \"{prof['name']}\", {min_units}, {max_units}).\n"
    
    # Can teach relationships
    lp_facts += "\n% Can teach relationships\n"
    for prof in professors:
        for course_id in prof.get('can_teach', []):
            lp_facts += f"can_teach({prof['id']}, {course_id}).\n"
    
    # Professor time preferences
    lp_facts += "\n% Professor time preferences\n"
    for prof in professors:
        for time_id in prof.get('pref_times', []):
            lp_facts += f"prof_pref_time({prof['id']}, {time_id}, 1).\n"
    
    # Room facts
    lp_facts += "\n% Room facts\n"
    for room in rooms:
        lp_facts += f"room({room['id']}).\n"
    
    lp_facts += "\n% Room information\n"
    for room in rooms:
        capacity = room.get('capacity', 30)
        is_lab = 1 if room.get('is_lab', False) else 0
        room_type = room.get('type', 'regular')
        lp_facts += f"room_info({room['id']}, \"{room['name']}\", {capacity}, {is_lab}, {room_type}).\n"
    
    # Room availability
    lp_facts += "\n% Room availability\n"
    for room in rooms:
        for time_id in room.get('available_times', []):
            lp_facts += f"room_avail({room['id']}, {time_id}).\n"
    
    # Timeslot facts
    lp_facts += "\n% Timeslot facts\n"
    for ts in timeslots:
        lp_facts += f"timeslot({ts['id']}).\n"
    
    lp_facts += "\n% Timeslot information\n"
    for ts in timeslots:
        start = ts.get('start_time', '09:00')
        end = ts.get('end_time', '11:00')
        day = ts.get('day', 'Monday')
        lp_facts += f"timeslot_info({ts['id']}, \"{day}\", \"{start}\", \"{end}\").\n"
    
    return lp_facts


def generate_lp_file(courses, professors, rooms, timeslots, output_file='scheduling_generated.lp'):
    """
    Generate a complete scheduling.lp file from data
    
    Args:
        courses, professors, rooms, timeslots: lists of dicts
        output_file: path to save generated LP file
    """
    
    # Read the template (without data)
    template = """% ========================================
% CLASS SCHEDULING SYSTEM IN ASP
% Generated from data files
% ========================================

% ========================================
% 1. FACTS - DOMAIN DEFINITIONS
% ========================================

"""
    
    # Add generated facts
    facts = generate_lp_facts(courses, professors, rooms, timeslots)
    
    # Add the rest of the template
    rest = """
% ========================================
% 2. DECISION RULES - TRY ALL POSSIBILITIES
% ========================================

% assign(Course, Professor, Room, Timeslot)
{assign(C, P, R, T) : can_teach(P, C), room_avail(R, T)} = 1 :- course(C).

% ========================================
% 3. DERIVED FACTS
% ========================================

% Get units for assignment
assign_units(C, P, R, T, U) :- assign(C, P, R, T), course_info(C, _, U, _, _, _).

% Get professor's total units
prof_total_units(P, U) :- professor(P), U = #sum { Units, C, R, T : assign_units(C, P, R, T, Units) }.

% ========================================
% 4. INCLUDE CONSTRAINT FILES
% ========================================

#include "constraints/hard/hc1.lp".
#include "constraints/hard/hc2.lp".
#include "constraints/hard/hc3.lp".
#include "constraints/hard/hc4.lp".
#include "constraints/hard/hc5.lp".

#include "constraints/soft/sc1.lp".
#include "constraints/soft/sc2.lp".
#include "constraints/soft/sc3.lp".
#include "constraints/soft/weight_config.lp".

% ========================================
% 5. DISPLAY RULES
% ========================================

#show assign/4.
#show prof_total_units/2.
"""
    
    # Combine all parts
    full_lp = template + facts + rest
    
    # Write to file
    with open(output_file, 'w', encoding='utf-8') as f:
        f.write(full_lp)
    
    print(f"Generated LP file: {output_file}")
    return output_file


# Example usage and test data
if __name__ == "__main__":
    
    # Sample data (same as in scheduling.lp)
    sample_courses = [
        {
            "id": "C001",
            "name": "Data Structures",
            "units": 3,
            "students": 30,
            "is_lab": False,
            "room_type": "regular"
        },
        {
            "id": "C002",
            "name": "Algorithms",
            "units": 3,
            "students": 25,
            "is_lab": False,
            "room_type": "regular"
        },
        {
            "id": "C003",
            "name": "Electronics Lab",
            "units": 2,
            "students": 20,
            "is_lab": True,
            "room_type": "electronics"
        }
    ]
    
    sample_professors = [
        {
            "id": "P001",
            "name": "Engr. Pio",
            "min_units": 6,
            "max_units": 27,
            "can_teach": ["C001", "C002"],
            "pref_times": ["T001", "T003", "T005"]
        },
        {
            "id": "P002",
            "name": "Engr. Owen",
            "min_units": 6,
            "max_units": 27,
            "can_teach": ["C002", "C003"],
            "pref_times": ["T002", "T004"]
        },
        {
            "id": "P003",
            "name": "Engr. Keanu",
            "min_units": 6,
            "max_units": 27,
            "can_teach": ["C001", "C003"],
            "pref_times": ["T001", "T003"]
        }
    ]
    
    sample_rooms = [
        {
            "id": "R001",
            "name": "Room A",
            "capacity": 40,
            "is_lab": False,
            "type": "regular",
            "available_times": ["T001", "T002", "T003", "T004", "T005"]
        },
        {
            "id": "R002",
            "name": "Room B",
            "capacity": 35,
            "is_lab": False,
            "type": "regular",
            "available_times": ["T001", "T002", "T003", "T004", "T005"]
        },
        {
            "id": "R003",
            "name": "Electronics Lab",
            "capacity": 20,
            "is_lab": True,
            "type": "electronics",
            "available_times": ["T001", "T003", "T005"]
        }
    ]
    
    sample_timeslots = [
        {"id": "T001", "day": "Monday", "start_time": "09:00", "end_time": "11:00"},
        {"id": "T002", "day": "Monday", "start_time": "11:00", "end_time": "13:00"},
        {"id": "T003", "day": "Tuesday", "start_time": "09:00", "end_time": "11:00"},
        {"id": "T004", "day": "Tuesday", "start_time": "11:00", "end_time": "13:00"},
        {"id": "T005", "day": "Wednesday", "start_time": "09:00", "end_time": "11:00"}
    ]
    
    # Generate LP file from data
    print("Data Loader Module Test")
    print("=" * 60)
    
    # Generate sample LP file
    output_path = os.path.join(os.path.dirname(__file__), 'scheduling_generated.lp')
    generate_lp_file(sample_courses, sample_professors, sample_rooms, sample_timeslots, output_path)
    
    print(f"\n✓ Generated scheduling file at: {output_path}")
    print("\nYou can now use this generated file with Clingo:")
    print(f"  clingo {os.path.basename(output_path)} 0")
