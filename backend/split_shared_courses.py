#!/usr/bin/env python3
"""
Split shared courses into department-specific records.

Problem: Courses like NSCS101 are shared between CPE and ECE. Editing one affects both.

Solution: Create separate course records for each department. To ensure uniqueness
in the database (which uses course_code as a lookup key), we'll suffix the course_code
with the department for shared courses.

Example:
  Before: NSCS101 (shared by CPE, ECE)
  After:  NSCS101 (CPE's copy), NSCS101 (ECE's copy) - same code, different course_id

Actually, looking at the seed_snapshot.py restore logic, it uses course_code as the
unique key. So we need a different approach:

Option A: Suffix shared course codes with department (NSCS101-CPE, NSCS101-ECE)
Option B: Keep them shared but handle edit differently in frontend

Let's go with Option A for the seed, but make the display name stay clean.
"""

import json
from pathlib import Path
from collections import defaultdict
import copy

SEED_PATH = Path(__file__).parent / "seed_data" / "final_seed_snapshot.json"

def main():
    with open(SEED_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    courses = data.get("courses", [])
    course_departments = data.get("course_departments", [])
    course_offerings = data.get("course_offerings", [])
    course_timeslots = data.get("course_timeslots", [])
    course_rooms = data.get("course_rooms", [])

    print(f"Loaded: {len(courses)} courses, {len(course_departments)} course_departments")

    # Build map: course_code -> list of department_ids
    cd_map = defaultdict(list)
    for cd in course_departments:
        code = (cd.get("course_code") or "").strip()
        dept = (cd.get("department_id") or "").strip()
        if code and dept and dept not in cd_map[code]:
            cd_map[code].append(dept)

    # Find shared courses
    shared_codes = {code for code, depts in cd_map.items() if len(depts) > 1}
    print(f"Found {len(shared_codes)} shared courses to split")

    # Build course lookup
    course_by_code = {(c.get("course_code") or "").strip(): c for c in courses}

    # Create new courses - split shared ones
    new_courses = []
    code_remap = {}  # (old_code, dept) -> new_code

    for c in courses:
        old_code = (c.get("course_code") or "").strip()
        
        if old_code in shared_codes:
            # Split into department-specific copies
            depts = cd_map[old_code]
            for dept in depts:
                new_code = f"{old_code}-{dept}"
                new_course = copy.deepcopy(c)
                new_course["course_code"] = new_code
                # Keep original name for display
                if "original_code" not in new_course:
                    new_course["original_code"] = old_code
                new_courses.append(new_course)
                code_remap[(old_code, dept)] = new_code
                print(f"  Split: {old_code} -> {new_code}")
        else:
            new_courses.append(c)
            # Single department - find which one
            depts = cd_map.get(old_code, [])
            for dept in depts:
                code_remap[(old_code, dept)] = old_code

    print(f"Courses: {len(courses)} -> {len(new_courses)}")

    # Update course_departments
    new_cd = []
    for cd in course_departments:
        old_code = (cd.get("course_code") or "").strip()
        dept = (cd.get("department_id") or "").strip()
        new_code = code_remap.get((old_code, dept), old_code)
        new_cd.append({
            **cd,
            "course_code": new_code,
        })
    print(f"course_departments: {len(course_departments)} -> {len(new_cd)}")

    # Update course_offerings
    new_offerings = []
    for o in course_offerings:
        old_code = (o.get("course_code") or "").strip()
        dept = (o.get("department_id") or "").strip()
        new_code = code_remap.get((old_code, dept), old_code)
        new_offerings.append({
            **o,
            "course_code": new_code,
        })
    print(f"course_offerings: {len(course_offerings)} -> {len(new_offerings)}")

    # Update course_timeslots (these reference course_code)
    # For shared courses, we need to duplicate timeslot requirements for each split
    new_ts = []
    for t in course_timeslots:
        old_code = (t.get("course_code") or "").strip()
        if old_code in shared_codes:
            # Duplicate for each department
            for dept in cd_map[old_code]:
                new_code = code_remap.get((old_code, dept), old_code)
                new_ts.append({
                    **t,
                    "course_code": new_code,
                })
        else:
            new_ts.append(t)
    print(f"course_timeslots: {len(course_timeslots)} -> {len(new_ts)}")

    # Update course_rooms
    new_rooms = []
    for r in course_rooms:
        old_code = (r.get("course_code") or "").strip()
        if old_code in shared_codes:
            for dept in cd_map[old_code]:
                new_code = code_remap.get((old_code, dept), old_code)
                new_rooms.append({
                    **r,
                    "course_code": new_code,
                })
        else:
            new_rooms.append(r)
    print(f"course_rooms: {len(course_rooms)} -> {len(new_rooms)}")

    # Write back
    data["courses"] = new_courses
    data["course_departments"] = new_cd
    data["course_offerings"] = new_offerings
    data["course_timeslots"] = new_ts
    data["course_rooms"] = new_rooms

    with open(SEED_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"\nWrote split seed to {SEED_PATH}")
    print(f"Final: {len(new_courses)} courses")
    print("\nShared courses have been split. Each department now has its own copy.")
    print("Course codes are now suffixed with department (e.g., NSCS101-CPE, NSCS101-ECE)")


if __name__ == "__main__":
    main()
