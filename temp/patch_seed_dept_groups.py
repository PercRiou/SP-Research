"""Patch final_seed_snapshot.json with department_groups and department_group_id."""
import json
import shutil
from datetime import datetime

path = "backend/seed_data/final_seed_snapshot.json"

# Backup
bak = path + ".bak-dept-groups-" + datetime.now().strftime("%Y%m%d-%H%M%S")
shutil.copy2(path, bak)
print(f"Backup: {bak}")

with open(path, "r", encoding="utf-8") as f:
    snap = json.load(f)

# 1) Department groups
dept_groups = [
    {"group_id": "ECE_CPE",    "group_code": "ECE_CPE",    "group_name": "ECE/CPE Department",            "description": None},
    {"group_id": "NATSCI",     "group_code": "NATSCI",     "group_name": "Natural Sciences Department",   "description": None},
    {"group_id": "CIVIL_ARCH", "group_code": "CIVIL_ARCH", "group_name": "Civil/Architecture Department", "description": None},
    {"group_id": "MATH",       "group_code": "MATH",       "group_name": "Mathematics Department",        "description": None},
]

# 2) Program-to-group mapping
mapping = {
    "ECE": "ECE_CPE", "CPE": "ECE_CPE",
    "BIO": "NATSCI",  "ENVI": "NATSCI",
    "CE":  "CIVIL_ARCH", "ARCH": "CIVIL_ARCH",
    "MATH": "MATH",
}
for d in snap["departments"]:
    d["department_group_id"] = mapping.get(d["department_id"])

# 3) Add ENVI if missing
codes = {d["department_id"] for d in snap["departments"]}
if "ENVI" not in codes:
    snap["departments"].append({
        "department_id": "ENVI",
        "department_code": "ENVI",
        "department_name": "Environmental Management",
        "description": None,
        "department_group_id": "NATSCI",
    })
    print("Added ENVI program")

# 4) Build ordered dict: insert department_groups right before departments
ordered = {}
for k, v in snap.items():
    if k == "departments":
        ordered["department_groups"] = dept_groups
    ordered[k] = v
if "department_groups" not in ordered:
    ordered["department_groups"] = dept_groups

with open(path, "w", encoding="utf-8") as f:
    json.dump(ordered, f, indent=2, ensure_ascii=False)

depts = len(ordered["departments"])
groups = len(ordered["department_groups"])
print(f"Saved: {groups} department_groups, {depts} departments")
