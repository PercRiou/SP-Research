"""Ensure required violation rules exist.

Usage (conda env recommended):
  python ensure_violation_rules.py

This is safe to run multiple times; it upserts by rule_code.
"""

import sys
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


from app.database import SessionLocal  # noqa: E402
from app import models  # noqa: E402


REQUIRED_RULES = [
    # Thesis-aligned constraint codes
    {"rule_code": "HC1", "rule_name": "Assign Offering", "constraint_type": "hard", "penalty_points": 40, "description": "Each course offering assigned to one professor, one room, and one timeslot."},
    {"rule_code": "HC2", "rule_name": "No Professor Overlap", "constraint_type": "hard", "penalty_points": 40, "description": "Professors must not teach two classes at the same time."},
    {"rule_code": "HC3", "rule_name": "No Room Overlap", "constraint_type": "hard", "penalty_points": 40, "description": "Rooms must not handle two classes at the same time."},
    {"rule_code": "HC4", "rule_name": "Room Capacity", "constraint_type": "hard", "penalty_points": 35, "description": "Room capacity must be respected."},
    {"rule_code": "HC5", "rule_name": "Room Type", "constraint_type": "hard", "penalty_points": 35, "description": "Room type must be respected (labs in lab rooms)."},
    {"rule_code": "HC6", "rule_name": "Correct Duration", "constraint_type": "hard", "penalty_points": 40, "description": "Class must be assigned to a timeslot with correct duration."},
    {"rule_code": "HC7", "rule_name": "Professor Consecutive Limit", "constraint_type": "hard", "penalty_points": 40, "description": "Professors must not exceed allowed consecutive classes."},
    {"rule_code": "HC8", "rule_name": "No Three Consecutive (Section)", "constraint_type": "hard", "penalty_points": 40, "description": "Three consecutive class schedules are not allowed."},
    {"rule_code": "HC9", "rule_name": "No Two Consecutive Labs", "constraint_type": "hard", "penalty_points": 35, "description": "Two consecutive laboratory classes are not allowed."},
    {"rule_code": "HC20", "rule_name": "No Two Consecutive 3-Hour Classes", "constraint_type": "hard", "penalty_points": 35, "description": "Two consecutive 3-hour classes are not allowed (section)."},
    {"rule_code": "HC10", "rule_name": "Professor Mastery", "constraint_type": "soft", "penalty_points": 0, "description": "Cross-department teaching is allowed; department mismatch is treated as a preference/warning."},
    {"rule_code": "HC11", "rule_name": "Multiple Sections for Oversize", "constraint_type": "hard", "penalty_points": 30, "description": "Courses exceeding room capacity must have two or more sections."},
    {"rule_code": "HC12", "rule_name": "No Activity Period Classes", "constraint_type": "hard", "penalty_points": 40, "description": "Classes are not allowed during activity periods."},
    {"rule_code": "HC13", "rule_name": "Professor Forbidden Timeslots", "constraint_type": "hard", "penalty_points": 30, "description": "Professors must not be scheduled in specific timeslots."},
    {"rule_code": "HC14", "rule_name": "Locked Professor", "constraint_type": "hard", "penalty_points": 30, "description": "There are courses locked to a specific professor."},
    {"rule_code": "HC15", "rule_name": "Locked Room", "constraint_type": "hard", "penalty_points": 30, "description": "There are courses locked to a specific room."},
    {"rule_code": "HC16", "rule_name": "Locked Timeslot", "constraint_type": "hard", "penalty_points": 30, "description": "There are courses locked to a specific timeslot."},
    {"rule_code": "HC17", "rule_name": "Standard Day Pairing", "constraint_type": "hard", "penalty_points": 30, "description": "Classes must follow standard day-pairing patterns."},
    {"rule_code": "HC18", "rule_name": "No Section Overlap", "constraint_type": "hard", "penalty_points": 40, "description": "A section must not have two classes at the same time."},
        {
            "rule_code": "HC19",
            "rule_name": "Rest Required (No Back-to-Back Classes)",
            "constraint_type": "soft",
            "penalty_points": 0,
            "description": "Back-to-back classes are allowed; this rule is kept for compatibility and is not penalized by default."
        },
    {"rule_code": "SC1", "rule_name": "Professor Preferred Timeslots", "constraint_type": "soft", "penalty_points": 10, "description": "The preferred timeslots of professors should be respected."},
    {"rule_code": "SC2", "rule_name": "Teaching Load Cap", "constraint_type": "soft", "penalty_points": 15, "description": "Professors should not exceed their maximum teaching load per semester (computed from course.pay_units; fallback to course.units; default cap 27)."},
    {"rule_code": "SC3", "rule_name": "Custodian Availability", "constraint_type": "soft", "penalty_points": 10, "description": "Custodian availability should be respected but may allow exceptions."},

    # Course-room assignments (future course room page)
    {"rule_code": "CR1", "rule_name": "Course Allowed Rooms", "constraint_type": "hard", "penalty_points": 35, "description": "If a course has allowed rooms configured (course_rooms), it must be scheduled only in those rooms (per meeting type)."},
    {"rule_code": "CR2", "rule_name": "Course Preferred Rooms", "constraint_type": "soft", "penalty_points": 5, "description": "If a course has preferred rooms configured (course_rooms.is_preferred), the schedule should use those rooms when possible."},

    # Backward-compatible legacy codes (kept so old data doesn't break)
    {"rule_code": "HR001", "rule_name": "Room Capacity Exceeded", "constraint_type": "hard", "penalty_points": 50, "description": "Course exceeds room capacity"},
    {"rule_code": "HR002", "rule_name": "Professor Double-Booked", "constraint_type": "hard", "penalty_points": 75, "description": "Professor assigned to two courses at the same time"},
    {"rule_code": "HR003", "rule_name": "Room Double-Booked", "constraint_type": "hard", "penalty_points": 75, "description": "Room assigned to two courses at the same time"},
    {"rule_code": "HR004", "rule_name": "Professor Forbidden Timeslot", "constraint_type": "hard", "penalty_points": 50, "description": "Professor scheduled on a forbidden timeslot"},
    {"rule_code": "HR005", "rule_name": "Course Timeslot Restriction", "constraint_type": "hard", "penalty_points": 50, "description": "Course scheduled outside allowed/required timeslot"},
    {"rule_code": "SR001", "rule_name": "Professor Preference Violation", "constraint_type": "soft", "penalty_points": 10, "description": "Professor scheduled outside preferred timeslot"},
]


def main() -> None:
    db = SessionLocal()
    try:
        changed = 0
        for rule_data in REQUIRED_RULES:
            existing = (
                db.query(models.ViolationRule)
                .filter(models.ViolationRule.rule_code == rule_data["rule_code"])
                .first()
            )
            if existing:
                # Keep user-customized penalties if they already differ; update only missing fields.
                if existing.rule_code in ("HC19", "HC10"):
                    # Allow policy changes (hard -> soft) to take effect.
                    existing.rule_name = rule_data["rule_name"]
                    existing.constraint_type = rule_data["constraint_type"]
                    existing.description = rule_data["description"]
                    if existing.penalty_points is None or int(existing.penalty_points) in (40, 10, 30):
                        existing.penalty_points = rule_data["penalty_points"]
                else:
                    existing.rule_name = existing.rule_name or rule_data["rule_name"]
                    existing.constraint_type = existing.constraint_type or rule_data["constraint_type"]
                    existing.description = existing.description or rule_data["description"]
                if existing.penalty_points is None:
                    existing.penalty_points = rule_data["penalty_points"]
            else:
                db.add(models.ViolationRule(**rule_data))
                changed += 1

        if changed:
            db.commit()
        print(f"OK: ensured violation_rules (inserted {changed})")
    finally:
        db.close()


if __name__ == "__main__":
    main()
