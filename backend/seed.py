"""Unified database seeding entrypoint.

This repo uses a single canonical seed: the captured final snapshot.

Usage (repo root):
    python backend/seed.py capture-final --out backend/seed_data/final_seed_snapshot.json
    python backend/seed.py final        --in  backend/seed_data/final_seed_snapshot.json --purge

Usage (from backend/):
    python seed.py capture-final --out seed_data/final_seed_snapshot.json
    python seed.py final        --in  seed_data/final_seed_snapshot.json --purge
"""

from __future__ import annotations

import argparse
import sys

from pathlib import Path


def _default_snapshot_path() -> str:
    # Resolve relative to this file so the command works regardless of cwd
    # (repo root, backend/, Docker container workdir, etc.).
    return str(Path(__file__).resolve().parent / "seed_data" / "final_seed_snapshot.json")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="seed", description="Unified seeding entrypoint")
    sub = parser.add_subparsers(dest="dataset", required=True)

    p_capture = sub.add_parser(
        "capture-final",
        help="Capture current DB state into a snapshot JSON to use as the final seed",
    )
    p_capture.add_argument(
        "--out",
        default=_default_snapshot_path(),
        help="Output snapshot path (default: backend/seed_data/final_seed_snapshot.json when run from repo root)",
    )

    p_final = sub.add_parser("final", help="Seed from the captured final snapshot JSON")
    p_final.add_argument(
        "--in",
        dest="inp",
        default=_default_snapshot_path(),
        help="Input snapshot path (default: backend/seed_data/final_seed_snapshot.json when run from repo root)",
    )
    p_final.add_argument("--purge", action="store_true", help="Wipe tables before seeding")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.dataset == "capture-final":
        from seed_snapshot import export_seed_snapshot

        export_seed_snapshot(out_path=Path(args.out), include_solver_outputs=False)
        return 0

    if args.dataset == "final":
        from seed_snapshot import apply_seed_snapshot

        apply_seed_snapshot(in_path=Path(args.inp), purge=bool(args.purge))
        return 0

    parser.error(f"Unknown dataset: {args.dataset}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
