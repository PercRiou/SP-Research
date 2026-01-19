"""Purge (delete) ALL data from the configured MySQL database.

This is intentionally destructive.

Usage (repo root):
  python backend/tools/purge_database.py --yes

DB connection uses the same env vars as the backend:
  DB_HOST, DB_PORT, DB_USER, DB_PASSWORD, DB_NAME
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Purge ALL database tables")
    p.add_argument(
        "--yes",
        action="store_true",
        help="Confirm the destructive purge (required)",
    )
    p.add_argument(
        "--schema",
        default=None,
        help="Optional schema/DB name override (default: current DB)",
    )
    p.add_argument(
        "--exclude",
        action="append",
        default=[],
        help="Table name to exclude (repeatable)",
    )
    return p


def purge_all(*, yes: bool, schema: str | None, exclude: list[str]) -> None:
    if not yes:
        raise SystemExit("Refusing to purge: pass --yes")

    from sqlalchemy import text
    from app.database import engine

    exclude_set = {t.strip() for t in (exclude or []) if str(t).strip()}

    with engine.begin() as conn:
        if schema:
            conn.execute(text("USE `" + schema.replace("`", "") + "`"))

        # Disable FK checks so we can truncate in any order.
        conn.execute(text("SET FOREIGN_KEY_CHECKS=0"))

        tables = conn.execute(
            text(
                """
                SELECT TABLE_NAME
                FROM INFORMATION_SCHEMA.TABLES
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_TYPE = 'BASE TABLE'
                ORDER BY TABLE_NAME
                """
            )
        ).fetchall()

        for (table_name,) in tables:
            if table_name in exclude_set:
                continue
            # Defensive quoting
            safe = table_name.replace("`", "")
            conn.execute(text(f"TRUNCATE TABLE `{safe}`"))

        conn.execute(text("SET FOREIGN_KEY_CHECKS=1"))


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    purge_all(yes=bool(args.yes), schema=args.schema, exclude=list(args.exclude))
    print("OK: purged all tables")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
