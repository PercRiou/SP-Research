import json
d = json.load(open('seed_data/final_seed_snapshot.json', 'r', encoding='utf-8'))
codes = [c['course_code'] for c in d['courses']]
dups = [c for c in codes if codes.count(c) > 1]
print(f"Courses: {len(d['courses'])}")
print(f"Course departments: {len(d['course_departments'])}")
print(f"Duplicates remaining: {set(dups) if dups else 'None'}")

# Check all courses have at least one department mapping
cd_codes = set(cd['course_code'] for cd in d['course_departments'] if cd.get('course_code'))
missing = [c['course_code'] for c in d['courses'] if c['course_code'] not in cd_codes]
print(f"Courses without department mapping: {missing if missing else 'None'}")
