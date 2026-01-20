"""Find likely duplicate professors across CPE/ECE CSVs.

This inspects `cpe_ece_department/CPE DATA.csv` and `ECE DATA.csv` and reports
professor names that map to the same canonical identity key.

Usage:
  python backend/tools/analyze_professor_duplicates_csv.py
  python backend/tools/analyze_professor_duplicates_csv.py --csv-dir cpe_ece_department

Notes:
- This is a heuristic because the CSVs don't contain real employee IDs.
- The seeder now derives a department-independent employee_id, so this script is
  mainly for data QA and for spotting inconsistent spellings.
"""

from __future__ import annotations

import argparse
import csv
import io
import re
from collections import defaultdict
from pathlib import Path


def _decode_csv_bytes(data: bytes) -> io.StringIO:
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return io.StringIO(data.decode(enc), newline="")
        except UnicodeDecodeError:
            continue
    return io.StringIO(data.decode("latin-1", errors="replace"), newline="")


_NAME_TITLE_PREFIX_RE = re.compile(
    r"^\s*(ENGR\.?|DR\.?|PROF\.?|MR\.?|MS\.?|MRS\.?)\s+",
    flags=re.IGNORECASE,
)
_NAME_SUFFIX_RE = re.compile(r"\s+(JR\.?|SR\.?|II|III|IV)\s*$", flags=re.IGNORECASE)


def _strip_titles(name: str) -> str:
    v = str(name or "").strip()
    while True:
        nv = _NAME_TITLE_PREFIX_RE.sub("", v)
        if nv == v:
            break
        v = nv.strip()
    v = _NAME_SUFFIX_RE.sub("", v).strip()
    return v


def _parse_professor_parts(name: str) -> tuple[str, str]:
    name = name.strip()
    if "," in name:
        last, first = name.split(",", 1)
        return first.strip(), last.strip()

    tokens = [t for t in re.split(r"\s+", name) if t]
    if not tokens:
        return "", ""
    if len(tokens) == 1:
        return "", tokens[0]
    return " ".join(tokens[:-1]), tokens[-1]


def _identity_key(name: str) -> str:
    cleaned = _strip_titles(name)
    first, last = _parse_professor_parts(cleaned)
    first_token = (first.split() or [""])[0].upper()
    last_token = (last.split() or [""])[-1].upper()
    key = f"{last_token}|{first_token}".strip("|")
    return key


def _iter_prof_names(path: Path) -> list[str]:
    data = path.read_bytes()
    reader = csv.DictReader(_decode_csv_bytes(data))
    out: list[str] = []
    for row in reader:
        raw = str(row.get("Professor Name") or "").strip()
        if not raw or raw in {"-", "N/A", "n/a"}:
            continue
        out.append(re.sub(r"\s+", " ", raw))
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Analyze likely duplicate professors across CPE/ECE CSVs")
    parser.add_argument(
        "--csv-dir",
        type=str,
        default=None,
        help="CSV folder (default: repo_root/cpe_ece_department)",
    )
    args = parser.parse_args()

    repo_root = Path(__file__).resolve().parents[2]
    csv_dir = Path(args.csv_dir) if args.csv_dir else (repo_root / "cpe_ece_department")

    cpe_path = csv_dir / "CPE DATA.csv"
    ece_path = csv_dir / "ECE DATA.csv"

    if not cpe_path.exists() or not ece_path.exists():
        raise SystemExit(f"Missing CSV files in {csv_dir}")

    cpe_names = _iter_prof_names(cpe_path)
    ece_names = _iter_prof_names(ece_path)

    by_key: dict[str, dict[str, set[str]]] = defaultdict(lambda: {"CPE": set(), "ECE": set()})

    for name in cpe_names:
        by_key[_identity_key(name)]["CPE"].add(name)
    for name in ece_names:
        by_key[_identity_key(name)]["ECE"].add(name)

    overlaps = [(k, v) for k, v in by_key.items() if v["CPE"] and v["ECE"]]
    overlaps.sort(key=lambda kv: kv[0])

    print(f"CSV dir: {csv_dir}")
    print(f"Found {len(overlaps)} identity key(s) appearing in BOTH CPE and ECE")

    for k, v in overlaps:
        cpe_list = "; ".join(sorted(v["CPE"]))
        ece_list = "; ".join(sorted(v["ECE"]))
        print("\n---")
        print(f"key={k}")
        print(f"CPE: {cpe_list}")
        print(f"ECE: {ece_list}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
