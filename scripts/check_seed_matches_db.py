"""Compare the repo snapshot to a freshly exported DB snapshot.

This is meant to answer: "Does backend/seed_data/final_seed_snapshot.json match what's in the DB?"

Workflow:
1) Export from DB (typically inside docker):
   docker compose exec -T backend python seed.py capture-final --out /tmp/db_snapshot.json
   docker cp "$(docker compose ps -q backend):/tmp/db_snapshot.json" backend/seed_data/_db_snapshot_check.json

2) Compare:
   python scripts/check_seed_matches_db.py \
     --repo backend/seed_data/final_seed_snapshot.json \
     --db   backend/seed_data/_db_snapshot_check.json

By default we ignore meta.exported_at (it changes every export).
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


def _load(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _strip_meta(payload: Any, *, ignore_exported_at: bool) -> Any:
    if not isinstance(payload, dict):
        return payload
    if not ignore_exported_at:
        return payload
    meta = payload.get("meta")
    if isinstance(meta, dict) and "exported_at" in meta:
        meta = dict(meta)
        meta.pop("exported_at", None)
        payload = dict(payload)
        payload["meta"] = meta
    return payload


@dataclass(frozen=True)
class Diff:
    path: str
    message: str


def _json_brief(value: Any, *, max_len: int = 240) -> str:
    try:
        s = json.dumps(value, ensure_ascii=False, sort_keys=True)
    except Exception:
        s = repr(value)
    if len(s) > max_len:
        return s[: max_len - 3] + "..."
    return s


def _diff(a: Any, b: Any, *, path: str = "$") -> list[Diff]:
    if type(a) is not type(b):
        return [Diff(path, f"Type differs: {type(a).__name__} vs {type(b).__name__}")]

    if isinstance(a, dict):
        diffs: list[Diff] = []
        a_keys = set(a.keys())
        b_keys = set(b.keys())
        for k in sorted(a_keys - b_keys):
            diffs.append(Diff(f"{path}.{k}", "Key missing in DB snapshot"))
        for k in sorted(b_keys - a_keys):
            diffs.append(Diff(f"{path}.{k}", "Extra key in DB snapshot"))
        for k in sorted(a_keys & b_keys):
            diffs.extend(_diff(a[k], b[k], path=f"{path}.{k}"))
        return diffs

    if isinstance(a, list):
        # Special-case sections where order is not meaningful and we want a clear
        # missing/extra summary.
        if path == "$.course_timeslots":
            def key(item: Any) -> tuple:
                if not isinstance(item, dict):
                    return ("<non-dict>", _json_brief(item))
                ts = item.get("timeslot")
                day = start = end = None
                if isinstance(ts, dict):
                    day = ts.get("day_of_week")
                    start = ts.get("start_time")
                    end = ts.get("end_time")
                return (
                    str(item.get("course_code") or ""),
                    str(item.get("meeting_type") or ""),
                    bool(item.get("is_required")),
                    str(day or ""),
                    str(start or ""),
                    str(end or ""),
                )

            a_keys = {key(x) for x in a}
            b_keys = {key(x) for x in b}
            diffs: list[Diff] = []
            if len(a) != len(b):
                diffs.append(Diff(path, f"List length differs: repo={len(a)} db={len(b)}"))
            missing = sorted(a_keys - b_keys)
            extra = sorted(b_keys - a_keys)
            if missing:
                diffs.append(Diff(path, f"Missing {len(missing)} course_timeslots in DB snapshot (sample: {missing[:5]})"))
            if extra:
                diffs.append(Diff(path, f"Extra {len(extra)} course_timeslots in DB snapshot (sample: {extra[:5]})"))
            return diffs

        diffs = []
        if len(a) != len(b):
            diffs.append(Diff(path, f"List length differs: repo={len(a)} db={len(b)}"))
        n = min(len(a), len(b))
        for i in range(n):
            diffs.extend(_diff(a[i], b[i], path=f"{path}[{i}]"))
        return diffs

    # primitives
    if a != b:
        return [Diff(path, f"Value differs: repo={_json_brief(a)} db={_json_brief(b)}")]

    return []


def _summarize(diffs: list[Diff], *, max_items: int) -> str:
    if not diffs:
        return "Snapshots match (after ignoring meta.exported_at)."

    lines: list[str] = []
    lines.append(f"Snapshots do NOT match: {len(diffs)} differing node(s).")

    # Highlight top-level sections that differ
    sections: dict[str, int] = {}
    for d in diffs:
        # $.<section>...
        sec = "unknown"
        if d.path.startswith("$."):
            rest = d.path[2:]
            sec = rest.split(".", 1)[0].split("[", 1)[0]
        sections[sec] = sections.get(sec, 0) + 1
    top = sorted(sections.items(), key=lambda kv: (-kv[1], kv[0]))
    lines.append("Top differing sections: " + ", ".join(f"{k}({v})" for k, v in top[:10]))

    lines.append("")
    lines.append("First differences:")
    for d in diffs[:max_items]:
        lines.append(f"- {d.path}: {d.message}")
    if len(diffs) > max_items:
        lines.append(f"... ({len(diffs) - max_items} more)")

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Compare repo final seed snapshot with DB-exported snapshot")
    p.add_argument("--repo", required=True, help="Path to backend/seed_data/final_seed_snapshot.json")
    p.add_argument("--db", required=True, help="Path to DB-exported snapshot JSON")
    p.add_argument(
        "--no-ignore-exported-at",
        action="store_true",
        help="Do not ignore meta.exported_at (normally changes every export)",
    )
    p.add_argument("--max", type=int, default=30, help="Max diff lines to print")
    args = p.parse_args(argv)

    repo_path = Path(args.repo)
    db_path = Path(args.db)

    repo = _strip_meta(_load(repo_path), ignore_exported_at=not args.no_ignore_exported_at)
    db = _strip_meta(_load(db_path), ignore_exported_at=not args.no_ignore_exported_at)

    diffs = _diff(repo, db)
    print(_summarize(diffs, max_items=int(args.max)))

    return 0 if not diffs else 1


if __name__ == "__main__":
    raise SystemExit(main())
