"""Quick API test for department and department-group endpoints."""
import requests
import sys

BASE = "http://localhost:8000/api"

def test(label, method, url, json_data=None, expect_status=None):
    try:
        r = getattr(requests, method)(url, json=json_data, timeout=5)
        status = "OK" if (expect_status is None or r.status_code == expect_status) else "FAIL"
        print(f"  [{status}] {method.upper()} {url} -> {r.status_code}", end="")
        if r.status_code >= 400:
            print(f"  body: {r.text[:200]}", end="")
        print()
        return r
    except Exception as e:
        print(f"  [ERROR] {method.upper()} {url} -> {e}")
        return None

print("=== Department Groups API ===")
test("list", "get", f"{BASE}/department-groups?skip=0&limit=100")
test("get one", "get", f"{BASE}/department-groups/ECE_CPE")
test("update", "put", f"{BASE}/department-groups/ECE_CPE", {"group_name": "ECE/CPE Department", "description": "test"})
test("get after update", "get", f"{BASE}/department-groups/ECE_CPE")

print("\n=== Departments (Programs) API ===")
test("list", "get", f"{BASE}/departments?skip=0&limit=100")
test("get one", "get", f"{BASE}/departments/CPE")
test("update", "put", f"{BASE}/departments/CPE", {"department_name": "Computer Engineering", "department_group_id": "ECE_CPE"})
test("get after update", "get", f"{BASE}/departments/CPE")
test("delete test", "delete", f"{BASE}/departments/ENVI")

# Re-create ENVI
test("recreate ENVI", "post", f"{BASE}/departments", {
    "department_code": "ENVI",
    "department_name": "Environmental Management",
    "department_group_id": "NATSCI",
})

print("\nDone.")
