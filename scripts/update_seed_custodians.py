"""
update_seed_custodians.py
Reads Custodian Data.csv and updates final_seed_snapshot.json with real custodian records,
replacing the placeholder CPECUST001/ECECUST001 entries and assigning correct custodians to rooms.
"""

import json
import csv
import copy
import shutil
from pathlib import Path

CUSTODIAN_CSV = Path(__file__).parent.parent / "cpe_ece_department" / "Custodian Data.csv"
SEED_JSON    = Path(__file__).parent.parent / "backend" / "seed_data" / "final_seed_snapshot.json"

DEFAULT_LAB_CAPACITY = 40

# Some historical snapshots contain duplicate "alias rooms" (e.g., CISCOLAB) alongside the
# actual room code (e.g., D413). The Custodian CSV "Room Alias" column should be treated as
# the canonical room code, so we normalize these seed-only codes to the canonical ones.
ROOM_CODE_NORMALIZATION = {
    "CISCOLAB": "D413",  # Cisco Laboratory
    "COMMLAB": "D317",  # Comm Laboratory
    "CADLAB2": "D314",  # CAD: Drafting lab 2
    "BIM_LAB": "EB210",  # BIM Laboratory (room alias / room code)
}

# Room codes that should be REMOVED from the rooms list entirely (these are legacy duplicates
# that exist alongside the canonical code).
ROOM_CODES_TO_REMOVE = {"CISCOLAB", "COMMLAB", "CADLAB2"}

# ---------------------------------------------------------------------------
# 1. Parse CSV  (multiline cells: Days, Morning times, Afternoon times)
# ---------------------------------------------------------------------------

def parse_time_str(t: str) -> str:
    """Convert a human-readable time like '7:30 AM' → '07:30:00' (24 h)."""
    import re
    t = t.strip()
    if not t or t.lower() == "none":
        return None
    # normalise separators: en-dash, hyphen
    t = re.sub(r"[–—]", "-", t)
    # we only care about the first half (start time)
    part = t.split("-")[0].strip()
    # remove spaces before AM/PM
    part = re.sub(r"\s+", " ", part).strip()
    from datetime import datetime
    for fmt in ("%I:%M %p", "%I %p", "%I:%M%p", "%I%p"):
        try:
            dt = datetime.strptime(part.upper(), fmt)
            return dt.strftime("%H:%M:%S")
        except ValueError:
            pass
    # try 24-hour plain number
    try:
        h = int(part)
        return f"{h:02d}:00:00"
    except ValueError:
        pass
    return None


def parse_time_end(t: str) -> str:
    """Get the END time from a range string like '7:30 AM - 11:30 AM'."""
    import re
    t = t.strip()
    if not t or t.lower() == "none":
        return None
    t = re.sub(r"[–—]", "-", t)
    parts = t.split("-")
    if len(parts) < 2:
        return None
    end = parts[-1].strip()
    end = re.sub(r"\s+", " ", end).strip()
    from datetime import datetime
    for fmt in ("%I:%M %p", "%I %p", "%I:%M%p", "%I%p"):
        try:
            dt = datetime.strptime(end.upper(), fmt)
            return dt.strftime("%H:%M:%S")
        except ValueError:
            pass
    try:
        h = int(end)
        return f"{h:02d}:00:00"
    except ValueError:
        pass
    return None


# time comparison helpers
from datetime import time as dtime

def t(s: str):
    if not s:
        return None
    h, m, sec = map(int, s.split(":"))
    return dtime(h, m, sec)


def earliest(a, b):
    if a is None: return b
    if b is None: return a
    ta, tb = t(a), t(b)
    return a if ta <= tb else b


def latest(a, b):
    if a is None: return b
    if b is None: return a
    ta, tb = t(a), t(b)
    return a if ta >= tb else b


def total_hours(start: str, end: str) -> float:
    if not start or not end:
        return 0.0
    h1, m1, _ = map(int, start.split(":"))
    h2, m2, _ = map(int, end.split(":"))
    return (h2 * 60 + m2 - h1 * 60 - m1) / 60.0


def read_custodians():
    """Return list of dicts with keys:
       room_alias, first_name, last_name, custodian_id, custodian_alias,
       work_start_time, work_end_time, max_daily_hours
    """
    custodians = {}   # custodian_id → info dict

    with CUSTODIAN_CSV.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            cid        = row["Custodian_ID"].strip()
            first      = row["First Name"].strip()
            last       = row["Last Name"].strip()
            alias      = row["Custodian Alias"].strip()
            room_alias = row["Room Alias"].strip()

            # The Day / Preferred Time fields contain newlines-as-list
            days      = [d.strip() for d in row["Day"].splitlines() if d.strip()]
            mornings  = [m.strip() for m in row["Preferred Time Morning"].splitlines() if m.strip()]
            afternoons= [a.strip() for a in row["Preferred TIme Afternoon"].splitlines() if a.strip()]

            # compute combined work window across all days
            all_starts, all_ends = [], []
            for i, day in enumerate(days):
                morn = mornings[i] if i < len(mornings) else "None"
                aft  = afternoons[i] if i < len(afternoons) else "None"
                ms, me = parse_time_str(morn), parse_time_end(morn)
                as_, ae = parse_time_str(aft),  parse_time_end(aft)
                for s in [ms, as_]:
                    if s: all_starts.append(s)
                for e in [me, ae]:
                    if e: all_ends.append(e)

            work_start = min(all_starts, key=lambda s: t(s)) if all_starts else "07:30:00"
            work_end   = max(all_ends,   key=lambda s: t(s)) if all_ends   else "18:00:00"

            # max daily hours: sum of morning window + afternoon window (take best day)
            best_hours = 0.0
            for i in range(len(days)):
                morn = mornings[i]  if i < len(mornings)   else "None"
                aft  = afternoons[i] if i < len(afternoons) else "None"
                ms, me = parse_time_str(morn), parse_time_end(morn)
                as_, ae = parse_time_str(aft),  parse_time_end(aft)
                h = total_hours(ms, me) + total_hours(as_, ae)
                if h > best_hours:
                    best_hours = h

            if cid not in custodians:
                custodians[cid] = {
                    "custodian_id":  cid,
                    "alias":         alias,
                    "first_name":    first,
                    "last_name":     last,
                    "work_start_time": work_start,
                    "work_end_time":   work_end,
                    "max_daily_hours": round(best_hours, 1),
                    "room_aliases":    [],
                }
            # merge time window across rooms handled by same custodian
            c = custodians[cid]
            c["work_start_time"] = earliest(c["work_start_time"], work_start)
            c["work_end_time"]   = latest(c["work_end_time"],   work_end)
            c["max_daily_hours"] = max(c["max_daily_hours"], round(best_hours, 1))
            c["room_aliases"].append(room_alias)

    return custodians


def read_room_alias_to_name() -> dict[str, str]:
    """Map room alias/code (e.g. EB114) -> human room name from the CSV."""
    mapping: dict[str, str] = {}
    with CUSTODIAN_CSV.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            alias = (row.get("Room Alias") or "").strip().upper()
            name = (row.get("Room") or "").strip()
            if alias and name:
                mapping.setdefault(alias, name)
    return mapping


def ensure_custodian_rooms_exist(seed: dict, custodian_room_codes: set[str], alias_to_name: dict[str, str]) -> int:
    """Ensure every room code mentioned in custodian CSV exists in seed['rooms'].

    The custodian CSV room aliases are treated as canonical room codes.
    Missing rooms are added as labs with a default capacity.
    """
    rooms = seed.get("rooms", [])
    existing = {str(r.get("room_code", "")).upper() for r in rooms}
    added = 0

    for rc in sorted(custodian_room_codes):
        if rc in existing:
            continue
        rooms.append(
            {
                "room_code": rc,
                "room_name": alias_to_name.get(rc, rc),
                "capacity": DEFAULT_LAB_CAPACITY,
                "is_lab": True,
                "custodian_employee_id": None,
                "notes": "Auto-added from Custodian Data.csv",
            }
        )
        existing.add(rc)
        added += 1

    seed["rooms"] = rooms
    return added


# ---------------------------------------------------------------------------
# 2. Build room-alias → custodian_id map
# ---------------------------------------------------------------------------

def build_room_custodian_map(custodians: dict) -> dict:
    """alias_code → employee_id string like 'C01'"""
    mapping = {}
    for cid, info in custodians.items():
        for alias in info["room_aliases"]:
            mapping[alias.upper()] = cid
    return mapping


def _dedupe_dict_list(items: list[dict], key_fn):
    seen = set()
    out = []
    for item in items:
        k = key_fn(item)
        if k in seen:
            continue
        seen.add(k)
        out.append(item)
    return out


def ensure_rooms_under_departments(
    seed: dict,
    department_ids: tuple[str, ...] = ("CPE", "ECE"),
    primary_department_id: str = "ECE",
) -> None:
    """Ensure every room_code appears in room_department for each department.

    Requirement: all rooms should be under the program of CPE and ECE.
    We also enforce that each room has exactly one primary mapping; if no
    primary exists, we default to `primary_department_id`.
    """
    room_codes = [r.get("room_code") for r in seed.get("rooms", []) if r.get("room_code")]
    room_dept = seed.get("room_department", [])

    by_room: dict[str, dict[str, dict]] = {}
    for rd in room_dept:
        rc = rd.get("room_code")
        did = rd.get("department_id")
        if not rc or not did:
            continue
        by_room.setdefault(rc, {})[did] = rd

    added = 0
    for rc in room_codes:
        existing = by_room.get(rc, {})
        for did in department_ids:
            if did in existing:
                continue
            room_dept.append({
                "room_code": rc,
                "department_id": did,
                "is_primary": (did == primary_department_id),
            })
            added += 1

    # If a room has no primary, set the primary department as primary.
    for rc in room_codes:
        entries = [rd for rd in room_dept if rd.get("room_code") == rc and rd.get("department_id") in department_ids]
        if not entries:
            continue
        if any(rd.get("is_primary") for rd in entries):
            continue
        for rd in entries:
            rd["is_primary"] = (rd.get("department_id") == primary_department_id)

    seed["room_department"] = _dedupe_dict_list(
        room_dept,
        lambda x: (x.get("room_code"), x.get("department_id")),
    )

    if added:
        print(f"Added {added} missing room_department mappings for {department_ids}.")


def normalize_room_codes(seed: dict) -> None:
    """Normalize seed-only room codes to canonical room codes and remove duplicates.

    - Removes rooms whose room_code is in ROOM_CODE_NORMALIZATION.
    - Rewrites all other occurrences of those room codes to their canonical code.
    - Dedupe room_department and course_rooms after rewrite.
    """
    rooms = seed.get("rooms", [])
    before = len(rooms)
    new_rooms = []
    for room in rooms:
        rc = str(room.get("room_code", ""))
        rc_up = rc.upper()
        if rc_up in ROOM_CODES_TO_REMOVE:
            continue
        if rc_up in ROOM_CODE_NORMALIZATION:
            new_code = ROOM_CODE_NORMALIZATION[rc_up]
            room["room_code"] = new_code
            # If we renamed BIM_LAB -> EB210, also fix the human name.
            if rc_up == "BIM_LAB":
                room["room_name"] = "BIM Laboratory"
        new_rooms.append(room)

    seed["rooms"] = new_rooms
    removed = before - len(seed["rooms"])

    def rewrite(obj):
        if isinstance(obj, list):
            for x in obj:
                rewrite(x)
            return
        if isinstance(obj, dict):
            for k, v in list(obj.items()):
                if k == "room_code" and isinstance(v, str):
                    up = v.upper()
                    if up in ROOM_CODE_NORMALIZATION:
                        obj[k] = ROOM_CODE_NORMALIZATION[up]
                        continue
                rewrite(v)

    for top_key, top_val in seed.items():
        if top_key == "rooms":
            continue
        rewrite(top_val)

    # Dedupe after rewrites (some entries already existed under canonical codes)
    if "room_department" in seed:
        seed["room_department"] = _dedupe_dict_list(
            seed["room_department"],
            lambda x: (x.get("room_code"), x.get("department_id")),
        )

    if "course_rooms" in seed:
        seed["course_rooms"] = _dedupe_dict_list(
            seed["course_rooms"],
            lambda x: (
                x.get("course_code"),
                x.get("room_code"),
                x.get("meeting_type"),
                x.get("is_preferred"),
                x.get("priority"),
            ),
        )

    # Sanity: ensure referenced rooms exist
    existing_room_codes = {str(r.get("room_code")).upper() for r in seed.get("rooms", [])}
    missing_course_rooms = sorted(
        {
            str(x.get("room_code")).upper()
            for x in seed.get("course_rooms", [])
            if str(x.get("room_code")).upper() not in existing_room_codes
        }
    )
    missing_room_department = sorted(
        {
            str(x.get("room_code")).upper()
            for x in seed.get("room_department", [])
            if str(x.get("room_code")).upper() not in existing_room_codes
        }
    )

    print(f"\nRoom-code normalization: removed {removed} duplicate alias-room entries")
    if missing_course_rooms:
        print(f"WARNING: course_rooms reference missing room codes: {missing_course_rooms}")
    if missing_room_department:
        print(f"WARNING: room_department reference missing room codes: {missing_room_department}")

    # Ensure all rooms are under both programs (CPE and ECE)
    ensure_rooms_under_departments(seed, ("CPE", "ECE"), primary_department_id="ECE")


# ---------------------------------------------------------------------------
# 3. Main update
# ---------------------------------------------------------------------------

def main():
    custodians = read_custodians()
    room_cust_map = build_room_custodian_map(custodians)
    custodian_room_codes = {alias.upper() for info in custodians.values() for alias in info["room_aliases"]}
    room_alias_to_name = read_room_alias_to_name()

    print("=== Custodians parsed from CSV ===")
    for cid, info in sorted(custodians.items()):
        print(f"  {cid} ({info['alias']}): {info['first_name']} {info['last_name']}")
        print(f"    rooms: {info['room_aliases']}")
        print(f"    hours: {info['work_start_time']} - {info['work_end_time']}, max {info['max_daily_hours']}h/day")

    # Backup
    backup = SEED_JSON.with_suffix(".json.bak-custodian-update")
    shutil.copy2(SEED_JSON, backup)
    print(f"\nBackup written to {backup}")

    with SEED_JSON.open(encoding="utf-8") as f:
        seed = json.load(f)

    # -----------------------------------------------------------------------
    # 3a. Replace custodians list
    # -----------------------------------------------------------------------
    # Build employee_id for each custodian: use the CSV Custodian_ID directly (C01 etc.)
    # But the JSON schema uses "employee_id" as a string — keep them as C01, C02 ...
    # Department assignment: all these custodians serve the ECE/CPE building;
    # we assign them to ECE (the primary department for these labs).

    # determine which department to associate: look at which rooms they serve
    # rooms in root ECE vs CPE — we'll check room_department later; for now use "ECE"
    # (adjust manually if needed)
    dept_id = "ECE"

    new_custodians = []
    for cid, info in sorted(custodians.items()):
        new_custodians.append({
            "employee_id":    cid,           # e.g. "C01"
            "first_name":     info["first_name"],
            "last_name":      info["last_name"],
            "department_id":  dept_id,
            "work_start_time": info["work_start_time"],
            "work_end_time":   info["work_end_time"],
            "max_daily_hours": info["max_daily_hours"],
            "notes":          f"Custodian alias: {info['alias']}",
        })

    seed["custodians"] = new_custodians
    print(f"\nReplaced custodians list with {len(new_custodians)} real custodians.")

    # Normalize legacy/seed-only room codes before assigning custodians so that
    # assignments happen on the canonical (alias) room codes (e.g., BIM_LAB -> EB210).
    normalize_room_codes(seed)

    # Ensure all custodian CSV rooms exist in the seed (e.g., EB114).
    added_rooms = ensure_custodian_rooms_exist(seed, custodian_room_codes, room_alias_to_name)
    if added_rooms:
        print(f"Added {added_rooms} missing rooms from Custodian Data.csv")
        # The normalization step already ensures CPE/ECE coverage for existing rooms,
        # but we added new rooms afterwards; enforce department mappings again.
        ensure_rooms_under_departments(seed, ("CPE", "ECE"), primary_department_id="ECE")

    # -----------------------------------------------------------------------
    # 3b. Update rooms: set custodian_employee_id by matching room_code alias
    # -----------------------------------------------------------------------
    updated_rooms = 0
    no_match = []

    for room in seed.get("rooms", []):
        rc = room["room_code"].upper()
        if rc in room_cust_map:
            new_val = room_cust_map[rc]
            old_val = room.get("custodian_employee_id")
            if old_val != new_val:
                print(f"  Room {room['room_code']}: {old_val} → {new_val}")
                room["custodian_employee_id"] = new_val
                updated_rooms += 1
        else:
            if room.get("custodian_employee_id") in ("CPECUST001", "ECECUST001"):
                # placeholder was assigned — clear it since we don't have real data for it
                print(f"  Room {room['room_code']}: clearing placeholder {room['custodian_employee_id']} (no CSV match)")
                room["custodian_employee_id"] = None
                updated_rooms += 1
        
        # Check for rooms that still have old placeholder IDs and clear them
        if room.get("custodian_employee_id") in ("CPECUST001", "ECECUST001"):
            print(f"  Room {room['room_code']}: clearing leftover placeholder {room['custodian_employee_id']}")
            room["custodian_employee_id"] = None
            updated_rooms += 1

        # Custodian Data indicates these are laboratories.
        if rc in custodian_room_codes:
            room["is_lab"] = True

    # also try matching by room_name components for cases like "D413" vs "CISCOLAB"
    # The CSV alias "D413" corresponds to room_code "D413" (exact) AND "CISCOLAB"
    # Let's also match by room_name containing the alias
    alias_to_custodian = {alias.upper(): cid for cid, info in custodians.items() for alias in info["room_aliases"]}
    for room in seed.get("rooms", []):
        if room.get("custodian_employee_id") is None:
            name_upper = room.get("room_name", "").upper()
            for alias_up, cid in alias_to_custodian.items():
                if alias_up in name_upper:
                    print(f"  Room {room['room_code']} (name match '{alias_up}'): None → {cid}")
                    room["custodian_employee_id"] = cid
                    updated_rooms += 1
                    break

    print(f"\nTotal rooms updated: {updated_rooms}")

    # -----------------------------------------------------------------------
    # 3c. Write back
    # -----------------------------------------------------------------------
    with SEED_JSON.open("w", encoding="utf-8") as f:
        json.dump(seed, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(f"\nDone. {SEED_JSON} updated.")

    # Summary
    print("\n=== Final room → custodian mapping ===")
    for room in seed.get("rooms", []):
        cust = room.get("custodian_employee_id")
        if cust:
            cname = next((f"{c['first_name']} {c['last_name']}" for c in new_custodians if c["employee_id"] == cust), cust)
            print(f"  {room['room_code']:20s} → {cust} ({cname})")
        else:
            print(f"  {room['room_code']:20s} → (none)")


if __name__ == "__main__":
    main()
