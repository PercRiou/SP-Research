"""Sync rooms in the canonical seed snapshot from an external Room Data CSV.

This updates:
- snapshot['rooms'] (room_name, capacity, is_lab, custodian_employee_id)
- snapshot['departments'] (adds missing departments referenced by Program/s)
- snapshot['room_department'] (adds mappings for recognized programs in Program/s)

It does NOT:
- change room_code values
- delete rooms, departments, or mappings
- modify timeslots or any solver outputs

Run from SP-Research/ (repo root):
    python backend/tools/sync_seed_rooms_from_room_data_csv.py \
        --room-csv "../Room Data.csv" \
        --seed backend/seed_data/final_seed_snapshot.json

By default, writes in-place (to --seed). Use --out to write elsewhere.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SEED_PATH = REPO_ROOT / "backend" / "seed_data" / "final_seed_snapshot.json"
DEFAULT_ROOM_CSV = REPO_ROOT.parent / "Room Data.csv"


def _load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _dump_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)


def _norm_ws(s: Any) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip())


def _tokenize_name(s: str) -> set[str]:
    s = _norm_ws(s)
    s = s.replace(".", " ")
    s = re.sub(r"[^A-Za-z0-9 ]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip().lower()
    return {t for t in s.split(" ") if t}


def _parse_int(value: Any) -> int | None:
    s = str(value or "").strip()
    if not s:
        return None
    try:
        return int(float(s))
    except Exception:
        return None


def _parse_bool(value: Any) -> bool:
    s = str(value or "").strip().lower()
    if s in {"yes", "y", "true", "1"}:
        return True
    if s in {"no", "n", "false", "0"}:
        return False
    return False


def _split_programs(raw: Any) -> list[str]:
    s = str(raw or "")
    if not s.strip():
        return []
    parts = [p.strip() for p in s.splitlines()]
    parts = [p for p in parts if p]
    # preserve order but unique (case-insensitive)
    seen: set[str] = set()
    out: list[str] = []
    for p in parts:
        k = p.casefold()
        if k in seen:
            continue
        seen.add(k)
        out.append(p)
    return out


@dataclass(frozen=True)
class DepartmentSpec:
    department_id: str
    department_code: str
    department_name: str
    description: str


_DEPT_SPECS: dict[str, DepartmentSpec] = {
    "CPE": DepartmentSpec(
        department_id="CPE",
        department_code="CPE",
        department_name="Computer Engineering",
        description="CPE sample department (seeded)",
    ),
    "ECE": DepartmentSpec(
        department_id="ECE",
        department_code="ECE",
        department_name="Electrical and Electronics Engineering",
        description="ECE sample department (seeded)",
    ),
    "MATH": DepartmentSpec(
        department_id="MATH",
        department_code="MATH",
        department_name="Mathematics",
        description="Auto-added from Room Data.csv",
    ),
    "BIO": DepartmentSpec(
        department_id="BIO",
        department_code="BIO",
        department_name="Biology",
        description="Auto-added from Room Data.csv",
    ),
    "ARCH": DepartmentSpec(
        department_id="ARCH",
        department_code="ARCH",
        department_name="Architecture",
        description="Auto-added from Room Data.csv",
    ),
    "CE": DepartmentSpec(
        department_id="CE",
        department_code="CE",
        department_name="Civil Engineering",
        description="Auto-added from Room Data.csv",
    ),
}


def _program_to_dept_id(program: str) -> str | None:
    """Map Room Data CSV 'Program/s' values to snapshot department_id values.

    Keep this mapping intentionally small and robust (substring based), since the
    CSV tends to use human-readable labels rather than strict IDs.
    """

    p = _norm_ws(program).casefold()
    if not p:
        return None

    # Engineering departments
    if "computer" in p and "engineering" in p:
        return "CPE"
    if "electronics" in p or "electrical" in p:
        return "ECE"

    # Other departments
    if "mathematics" in p or p == "math" or p.startswith("math"):
        return "MATH"
    if "biology" in p or p == "bio" or p.startswith("bio"):
        return "BIO"
    if "architecture" in p or p == "arch" or p.startswith("arch"):
        return "ARCH"
    if "civil" in p:
        return "CE"

    return None


def _ensure_department(snapshot: dict[str, Any], dept_id: str) -> None:
    spec = _DEPT_SPECS.get(dept_id)
    if spec is None:
        # Unknown department id; do not auto-create.
        return

    depts = snapshot.get("departments")
    if not isinstance(depts, list):
        depts = []
        snapshot["departments"] = depts

    existing_ids = {
        str(d.get("department_id") or "").strip()
        for d in depts
        if isinstance(d, dict)
    }
    if dept_id in existing_ids:
        return

    depts.append(
        {
            "department_id": spec.department_id,
            "department_code": spec.department_code,
            "department_name": spec.department_name,
            "description": spec.description,
        }
    )


def _normalize_room_department_primaries(room_dept: list[dict[str, Any]]) -> int:
    """Ensure at most one primary department per room_code.

    Keep an existing primary when present; if there are multiple primaries,
    prefer ECE, then CPE, otherwise keep the first primary encountered.
    """

    primaries_by_room: dict[str, list[dict[str, Any]]] = {}
    for rd in room_dept:
        if not isinstance(rd, dict):
            continue
        if not bool(rd.get("is_primary", False)):
            continue
        rc = str(rd.get("room_code") or "").strip()
        if not rc:
            continue
        primaries_by_room.setdefault(rc, []).append(rd)

    fixed = 0
    for rc, primaries in primaries_by_room.items():
        if len(primaries) <= 1:
            continue

        def _did(x: dict[str, Any]) -> str:
            return str(x.get("department_id") or "").strip()

        keep: dict[str, Any]
        keep = next((p for p in primaries if _did(p) == "ECE"), primaries[0])
        if _did(keep) != "ECE":
            keep = next((p for p in primaries if _did(p) == "CPE"), keep)

        for p in primaries:
            if p is keep:
                continue
            if bool(p.get("is_primary", False)):
                p["is_primary"] = False
                fixed += 1

    return fixed


@dataclass
class RoomAgg:
    room_code: str
    room_name: str | None = None
    capacity: int | None = None
    is_lab: bool | None = None
    custodian_raws: list[str] = field(default_factory=list)
    programs: list[str] = field(default_factory=list)

    def merge(self, *, room_name: str | None, capacity: int | None, is_lab: bool | None, custodian_raw: str | None, programs: list[str]) -> None:
        if room_name and (not self.room_name or len(room_name) > len(self.room_name)):
            self.room_name = room_name
        if capacity is not None:
            self.capacity = max(self.capacity or 0, capacity)
        if is_lab is not None:
            self.is_lab = bool(self.is_lab) or bool(is_lab)
        if custodian_raw:
            cr = _norm_ws(custodian_raw)
            if cr and cr not in self.custodian_raws:
                self.custodian_raws.append(cr)
        # union programs (preserve order)
        seen = {p.casefold() for p in self.programs}
        for p in programs:
            k = p.casefold()
            if k in seen:
                continue
            seen.add(k)
            self.programs.append(p)


def _match_custodian_employee_id(snapshot: dict[str, Any], custodian_raw: str) -> str | None:
    raw = _norm_ws(custodian_raw)
    if not raw:
        return None

    raw_tokens = _tokenize_name(raw)
    if not raw_tokens:
        return None

    custodians = snapshot.get("custodians", []) or []
    best_emp: str | None = None
    best_score = 0

    for c in custodians:
        emp = str(c.get("employee_id") or "").strip()
        if not emp:
            continue
        full = f"{c.get('first_name') or ''} {c.get('last_name') or ''}".strip()
        tokens = _tokenize_name(full)
        if not tokens:
            continue
        score = len(tokens & raw_tokens)
        if score > best_score:
            best_score = score
            best_emp = emp

    # Require at least a last name + first name match (2 tokens)
    if best_score >= 2:
        return best_emp
    return None


def _read_room_data_csv(path: Path) -> tuple[dict[str, RoomAgg], list[str]]:
    if not path.exists():
        raise FileNotFoundError(f"Room CSV not found: {path}")

    errors: list[str] = []
    out: dict[str, RoomAgg] = {}

    with path.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames:
            return {}, ["Room CSV has no headers"]

        for i, row in enumerate(reader, start=2):
            room_code = _norm_ws(row.get("Room Code"))
            room_name = _norm_ws(row.get("Room Name")) or None
            capacity = _parse_int(row.get("Room Capacity"))
            is_lab = _parse_bool(row.get("Lab")) if _norm_ws(row.get("Lab")) else None
            custodian = _norm_ws(row.get("Custodian")) or None
            programs = _split_programs(row.get("Program/s"))

            if not room_code:
                # Can't seed without stable natural key
                continue

            agg = out.get(room_code)
            if agg is None:
                agg = RoomAgg(room_code=room_code)
                out[room_code] = agg
            agg.merge(room_name=room_name, capacity=capacity, is_lab=is_lab, custodian_raw=custodian, programs=programs)

            # Light sanity checks
            if capacity is not None and capacity <= 0:
                errors.append(f"Line {i}: non-positive capacity for room_code={room_code}: {capacity}")

    return out, errors


def sync(*, seed_path: Path, room_csv_path: Path, out_path: Path | None, dry_run: bool) -> int:
    snapshot = _load_json(seed_path)
    room_aggs, parse_errors = _read_room_data_csv(room_csv_path)

    if parse_errors:
        print("CSV warnings:")
        for e in parse_errors[:50]:
            print(f"- {e}")
        if len(parse_errors) > 50:
            print(f"... ({len(parse_errors) - 50} more)")

    rooms: list[dict[str, Any]] = list(snapshot.get("rooms") or [])
    rooms_by_code: dict[str, dict[str, Any]] = {}
    for r in rooms:
        code = str(r.get("room_code") or "").strip()
        if code and code not in rooms_by_code:
            rooms_by_code[code] = r

    dept_ids = {str(d.get("department_id")) for d in (snapshot.get("departments") or []) if d.get("department_id")}

    updated = 0
    added = 0
    custodian_unmatched: list[str] = []

    for code, agg in sorted(room_aggs.items(), key=lambda kv: kv[0]):
        existing = rooms_by_code.get(code)

        # Determine custodian from best-match among candidates
        cust_emp: str | None = None
        for raw in agg.custodian_raws:
            cust_emp = _match_custodian_employee_id(snapshot, raw)
            if cust_emp:
                break
        if agg.custodian_raws and not cust_emp:
            custodian_unmatched.append(f"{code}: {agg.custodian_raws[0]}")

        if existing is not None:
            changed = False
            if agg.room_name and existing.get("room_name") != agg.room_name:
                existing["room_name"] = agg.room_name
                changed = True
            if agg.capacity is not None and int(existing.get("capacity") or 0) != int(agg.capacity):
                existing["capacity"] = int(agg.capacity)
                changed = True
            if agg.is_lab is not None and bool(existing.get("is_lab", False)) != bool(agg.is_lab):
                existing["is_lab"] = bool(agg.is_lab)
                changed = True
            if cust_emp and existing.get("custodian_employee_id") != cust_emp:
                existing["custodian_employee_id"] = cust_emp
                changed = True
            if changed:
                updated += 1
        else:
            rooms.append(
                {
                    "room_code": code,
                    "room_name": agg.room_name or code,
                    "capacity": int(agg.capacity or 40),
                    "is_lab": bool(agg.is_lab or False),
                    "custodian_employee_id": cust_emp,
                    "notes": None,
                }
            )
            added += 1

    # Update / add room_department mappings for recognized programs
    room_dept: list[dict[str, Any]] = list(snapshot.get("room_department") or [])
    rd_index: dict[tuple[str, str], dict[str, Any]] = {}
    for rd in room_dept:
        rc = str(rd.get("room_code") or "").strip()
        did = str(rd.get("department_id") or "").strip()
        if rc and did:
            rd_index[(rc, did)] = rd

    # Track rooms that already have a primary mapping.
    room_has_primary: set[str] = set()
    for rd in room_dept:
        if not isinstance(rd, dict):
            continue
        if not bool(rd.get("is_primary", False)):
            continue
        rc = str(rd.get("room_code") or "").strip()
        if rc:
            room_has_primary.add(rc)

    rd_added = 0
    for code, agg in room_aggs.items():
        mapped: list[str] = []
        for p in agg.programs:
            did = _program_to_dept_id(p)
            if did and did not in mapped:
                # Create the department record in the snapshot if missing.
                if did not in dept_ids:
                    _ensure_department(snapshot, did)
                    dept_ids.add(did)
                mapped.append(did)

        # Only add mappings if present in programs
        if not mapped:
            continue

        # Choose primary (stable + consistent with existing seed convention).
        if "ECE" in mapped:
            primary = "ECE"
        elif "CPE" in mapped:
            primary = "CPE"
        else:
            primary = mapped[0]

        # Don't introduce a new primary if one already exists.
        allow_new_primary = code not in room_has_primary
        for did in mapped:
            key = (code, did)
            if key in rd_index:
                continue
            room_dept.append({"room_code": code, "department_id": did, "is_primary": bool(allow_new_primary and did == primary)})
            rd_added += 1

        if allow_new_primary and mapped:
            room_has_primary.add(code)

    snapshot["rooms"] = rooms
    # snapshot['departments'] may have been updated by _ensure_department()
    snapshot["room_department"] = room_dept

    primaries_fixed = _normalize_room_department_primaries(snapshot["room_department"])

    if custodian_unmatched:
        print("Unmatched custodians (room_code: raw name):")
        for s in custodian_unmatched[:50]:
            print(f"- {s}")
        if len(custodian_unmatched) > 50:
            print(f"... ({len(custodian_unmatched) - 50} more)")

    print("Sync summary:")
    print(f"- rooms in CSV (unique room_code): {len(room_aggs)}")
    print(f"- rooms updated: {updated}")
    print(f"- rooms added: {added}")
    print(f"- room_department mappings added: {rd_added}")
    print(f"- room_department primaries normalized: {primaries_fixed}")

    if dry_run:
        print("Dry-run: no file written")
        return 0

    target = out_path or seed_path
    _dump_json(target, snapshot)
    print(f"Wrote: {target}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--seed", default=str(DEFAULT_SEED_PATH), help="Seed snapshot JSON path")
    p.add_argument("--room-csv", default=str(DEFAULT_ROOM_CSV), help="Room Data CSV path")
    p.add_argument("--out", default="", help="Write output to this path (default: in-place)")
    p.add_argument("--dry-run", action="store_true")

    args = p.parse_args(argv)
    seed_path = Path(args.seed).resolve()
    room_csv = Path(args.room_csv).resolve()
    out_path = Path(args.out).resolve() if args.out else None

    return sync(seed_path=seed_path, room_csv_path=room_csv, out_path=out_path, dry_run=bool(args.dry_run))


if __name__ == "__main__":
    raise SystemExit(main())
