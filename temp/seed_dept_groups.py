"""Seed department groups and assign programs to them."""
import requests
import json
import sys

BASE = "http://localhost:8000/api"

def main():
    # 1) Check existing programs
    r = requests.get(f"{BASE}/departments?skip=0&limit=100")
    r.raise_for_status()
    programs = r.json()
    print("=== Existing Programs ===")
    for d in programs:
        print(f"  {d['department_id']:6s} | {d['department_code']:6s} | {d['department_name']:<40s} | group: {d.get('department_group_id')}")

    # 2) Check existing groups
    r2 = requests.get(f"{BASE}/department-groups?skip=0&limit=100")
    r2.raise_for_status()
    existing_groups = {g["group_code"]: g for g in r2.json()}
    print(f"\n=== Existing Department Groups ({len(existing_groups)}) ===")
    for g in existing_groups.values():
        print(f"  {g['group_id']:10s} | {g['group_code']:10s} | {g['group_name']}")

    # 3) Define desired groups
    desired_groups = [
        {"group_code": "ECE_CPE",    "group_name": "ECE/CPE Department"},
        {"group_code": "NATSCI",     "group_name": "Natural Sciences Department"},
        {"group_code": "CIVIL_ARCH", "group_name": "Civil/Architecture Department"},
        {"group_code": "MATH",       "group_name": "Mathematics Department"},
    ]

    # 4) Create groups that don't exist yet
    created_groups = {}
    for g in desired_groups:
        if g["group_code"] in existing_groups:
            print(f"\n  [skip] Group '{g['group_code']}' already exists")
            created_groups[g["group_code"]] = existing_groups[g["group_code"]]
        else:
            r3 = requests.post(f"{BASE}/department-groups", json=g)
            if r3.status_code in (200, 201):
                created = r3.json()
                created_groups[g["group_code"]] = created
                print(f"\n  [created] Group '{created['group_code']}' -> group_id={created['group_id']}")
            else:
                print(f"\n  [ERROR] Creating group '{g['group_code']}': {r3.status_code} {r3.text}")

    # 5) Define program -> group mapping (by department_code)
    program_to_group = {
        "ECE":  "ECE_CPE",
        "CPE":  "ECE_CPE",
        "BIO":  "NATSCI",
        "CE":   "CIVIL_ARCH",
        "ARCH": "CIVIL_ARCH",
        "MATH": "MATH",
    }

    # 6) Also create 'ENVI' program if it doesn't exist (no offerings yet)
    prog_codes = {d["department_code"] for d in programs}
    if "ENVI" not in prog_codes:
        print("\n  [creating] Program 'ENVI' (Environmental Management) ...")
        r_envi = requests.post(f"{BASE}/departments", json={
            "department_code": "ENVI",
            "department_name": "Environmental Management",
            "department_group_id": created_groups.get("NATSCI", {}).get("group_id"),
        })
        if r_envi.status_code in (200, 201):
            envi = r_envi.json()
            print(f"  [created] Program ENVI -> id={envi['department_id']}")
            programs.append(envi)
        else:
            print(f"  [ERROR] Creating ENVI: {r_envi.status_code} {r_envi.text}")
    else:
        # Still assign to group
        program_to_group["ENVI"] = "NATSCI"

    # 7) Assign programs to their groups
    print("\n=== Assigning programs to groups ===")
    for d in programs:
        code = d["department_code"]
        if code not in program_to_group:
            print(f"  [skip] '{code}' - no group mapping defined")
            continue
        group_code = program_to_group[code]
        group = created_groups.get(group_code)
        if not group:
            print(f"  [skip] '{code}' - group '{group_code}' not found")
            continue

        current_group = d.get("department_group_id")
        if current_group == group["group_id"]:
            print(f"  [skip] '{code}' already assigned to '{group_code}'")
            continue

        r4 = requests.put(f"{BASE}/departments/{d['department_id']}", json={
            "department_code": d["department_code"],
            "department_name": d["department_name"],
            "department_group_id": group["group_id"],
        })
        if r4.status_code == 200:
            print(f"  [assigned] '{code}' -> '{group_code}' ({group['group_name']})")
        else:
            print(f"  [ERROR] Assigning '{code}': {r4.status_code} {r4.text}")

    # 8) Final state
    print("\n=== Final State ===")
    r_final = requests.get(f"{BASE}/departments?skip=0&limit=100")
    for d in r_final.json():
        print(f"  {d['department_code']:6s} | {d['department_name']:<40s} | group_id: {d.get('department_group_id') or '(none)'}")

    print("\nDone!")

if __name__ == "__main__":
    main()
