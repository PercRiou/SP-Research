"""Required ViolationRule rows.

This module is imported by:
- backend/app/main.py (startup upsert)
- backend/seed_from_csv.py (default rule bootstrap)

The repository historically stored the canonical rule list in seed snapshots.
To avoid duplicating a large static list here, we load the base rules from the
latest snapshot (when available) and then append any code-defined additions.

If the snapshot is missing/unreadable, we fall back to a minimal list.
"""

from __future__ import annotations

import json
from pathlib import Path


def _update_rule_fields(
    rules: list[dict[str, object]],
    rule_code: str,
    **fields: object,
) -> None:
    code = str(rule_code or "").strip()
    if not code:
        return
    for r in rules:
        if str(r.get("rule_code") or "").strip() == code:
            for k, v in fields.items():
                r[k] = v
            return


def _load_rules_from_snapshot() -> list[dict[str, object]]:
    candidates = [
        Path(__file__).resolve().parent / "seed_data" / "_db_snapshot_latest.json",
        Path(__file__).resolve().parent / "seed_data" / "_export_from_db.json",
    ]

    for p in candidates:
        try:
            if not p.exists():
                continue
            data = json.loads(p.read_text(encoding="utf-8"))
            rules = data.get("violation_rules")
            if isinstance(rules, list) and rules:
                # Normalize to dict objects.
                out: list[dict[str, object]] = []
                for r in rules:
                    if isinstance(r, dict) and r.get("rule_code"):
                        out.append(r)
                if out:
                    return out
        except Exception:
            continue

    return []


_base_rules = _load_rules_from_snapshot()

if not _base_rules:
    _base_rules = [
        {
            "rule_code": "SC1",
            "rule_name": "Professor preferred timeslots",
            "constraint_type": "soft",
            "enabled": True,
            "penalty_points": 10,
            "description": "Prefer professor preferred timeslots when specified.",
        },
        {
            "rule_code": "SC2",
            "rule_name": "Teaching load cap",
            "constraint_type": "soft",
            "enabled": True,
            "penalty_points": 15,
            "description": "Discourage professor overload beyond max teaching units.",
        },
        {
            "rule_code": "SC3",
            "rule_name": "Custodian availability",
            "constraint_type": "soft",
            "enabled": True,
            "penalty_points": 10,
            "description": "Prefer classes within custodian working hours when a room has a custodian.",
        },
        {
            "rule_code": "SC4",
            "rule_name": "First-year late cutoff",
            "constraint_type": "soft",
            "enabled": True,
            "penalty_points": 10,
            "description": "Discourage first-year classes starting at/after the late cutoff.",
        },
    ]


# Normalize canonical rule points when loaded from snapshots.
_update_rule_fields(_base_rules, "SC4", penalty_points=10)


def _ensure_rule(rules: list[dict[str, object]], rule: dict[str, object]) -> None:
    code = str(rule.get("rule_code") or "").strip()
    if not code:
        return
    if any(str(r.get("rule_code") or "").strip() == code for r in rules):
        return
    rules.append(rule)


# SC5: Professor gap (triple-based, duration-aware)
_ensure_rule(
    _base_rules,
    {
        "rule_code": "SC5",
        "rule_name": "Professor time gap",
        "constraint_type": "soft",
        "enabled": True,
        "penalty_points": 10,
        "description": "Prefer breaks (class–free–class) for the same professor on the same day, but penalize only when the middle (idle) slot duration exceeds 90 minutes (configurable via SC5_MAX_GAP_MINUTES).",
    },
)


# SC6: Teaching Days Gap (<=4 days/week preferred; consecutive days preferred)
_ensure_rule(
    _base_rules,
    {
        "rule_code": "SC6",
        "rule_name": "Teaching days gap",
        "constraint_type": "soft",
        "enabled": True,
        "penalty_points": 10,
        "description": "Prefer each professor to teach on no more than 4 days per week, and prefer those teaching days to be consecutive (clustered into a continuous block).",
    },
)


# Keep SC6 semantics + penalty in sync even when loaded from older snapshots.
_update_rule_fields(
    _base_rules,
    "SC6",
    penalty_points=10,
    rule_name="Teaching days gap",
    constraint_type="soft",
    description="Prefer each professor to teach on no more than 4 days per week, and prefer those teaching days to be consecutive (clustered into a continuous block).",
)


# Exported symbol used by the app.
REQUIRED_RULES: list[dict[str, object]] = list(_base_rules)
