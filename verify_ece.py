import urllib.request
import json
import sys

try:
    print("Checking ECE Department Courses (urllib)...")
    url = "http://localhost:8000/api/departments/ECE/courses"
    with urllib.request.urlopen(url) as response:
        data = json.loads(response.read().decode())
    
    if isinstance(data, list):
        print(f"Success! Found {len(data)} courses for ECE.")
        if len(data) > 0:
            print("First course:", data[0].get('course_code', 'Unknown'))
    else:
        print("Response is not a list:", data)

except Exception as e:
    print(f"FAILED: {e}")
    sys.exit(1)
