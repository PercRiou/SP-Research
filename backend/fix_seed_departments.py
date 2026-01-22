#!/usr/bin/env python3
"""
Fix final_seed_snapshot.json: remove duplicate courses and ensure all courses
have proper department mappings via course_departments.

The seed uses course_code as the key (no course_id in the JSON).
This script:
1. Detects duplicate courses by course_code
2. Keeps only one record per unique course_code
3. Ensures course_departments has an entry for each course_code with a valid department_id
4. Deduplicates course_departments entries
5. Writes out the cleaned seed file
"""

import json
from pathlib import Path
from collections import defaultdict

SEED_PATH = Path(__file__).parent / "seed_data" / "final_seed_snapshot.json"

def main():
    with open(SEED_PATH, "r", encoding="utf-8") as f:
        data = json.load(f)

    courses = data.get("courses", [])
    course_departments = data.get("course_departments", [])
    course_offerings = data.get("course_offerings", [])

    print(f"Loaded: {len(courses)} courses, {len(course_departments)} course_departments, {len(course_offerings)} offerings")

    # Build set of existing (course_code, department_id) mappings
    existing_cd = set()
    for cd in course_departments:
        code = (cd.get("course_code") or "").strip()
        dept = (cd.get("department_id") or "").strip()
        if code and dept:
            existing_cd.add((code, dept))

    # Deduplicate courses by course_code, keep first occurrence
    seen_codes = set()
    canonical_courses = []
    duplicates = []

    for c in courses:
        code = (c.get("course_code") or "").strip()
        if code in seen_codes:
            duplicates.append(code)
        else:
            seen_codes.add(code)
            canonical_courses.append(c)

    print(f"Found {len(duplicates)} duplicate course entries: {duplicates}")
    print(f"Canonical courses: {len(canonical_courses)}")

    # Infer department from offerings for courses missing from course_departments
    offering_dept_map = defaultdict(set)
    for o in course_offerings:
        code = (o.get("course_code") or "").strip()
        dept = (o.get("department_id") or "").strip()
        if code and dept:
            offering_dept_map[code].add(dept)

    # Ensure every course has at least one course_departments entry
    new_cd_entries = []
    for c in canonical_courses:
        code = (c.get("course_code") or "").strip()
        # Check if already has a mapping
        has_mapping = any(code == x[0] for x in existing_cd)
        if not has_mapping:
            # Try to infer from offerings
            depts = offering_dept_map.get(code, set())
            if depts:
                for dept in depts:
                    if (code, dept) not in existing_cd:
                        new_cd_entries.append({
                            "course_code": code,
                            "department_id": dept,
                            "is_primary": True,
                        })
                        existing_cd.add((code, dept))
                        print(f"  Added missing course_department: {code} -> {dept}")
            else:
                print(f"  WARNING: Course {code} has no department mapping and no offerings to infer from")

    # Dedupe course_departments
    cd_seen = set()
    updated_cd = []
    for cd in course_departments + new_cd_entries:
        code = (cd.get("course_code") or "").strip()
        dept = (cd.get("department_id") or "").strip()
        if not code or not dept:
            continue
        key = (code, dept)
        if key not in cd_seen:
            cd_seen.add(key)
            updated_cd.append(cd)

    print(f"course_departments: {len(course_departments)} -> {len(updated_cd)}")

    # Write back
    data["courses"] = canonical_courses
    data["course_departments"] = updated_cd

    with open(SEED_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"\nWrote cleaned seed to {SEED_PATH}")
    print(f"Final: {len(canonical_courses)} courses, {len(updated_cd)} course_departments")


if __name__ == "__main__":
    main()
