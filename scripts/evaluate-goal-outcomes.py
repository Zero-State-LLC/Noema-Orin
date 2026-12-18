#!/usr/bin/env python3
"""Aggregate exact goal-bound canonical outcomes from local, copied mind records only."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from noema_orin.goal_outcome_eval import evaluate_minds_root


def parse_roles(raw: str) -> dict[str, str]:
    roles: dict[str, str] = {}
    for item in raw.split(","):
        if not item or "=" not in item:
            raise ValueError("roles must be comma-separated member=role pairs")
        member, role = item.split("=", 1)
        if not member or not role or member in roles:
            raise ValueError("roles must contain unique nonempty member=role pairs")
        roles[member] = role
    if not roles:
        raise ValueError("at least one member=role pair is required")
    return roles


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--minds-root", required=True, type=Path,
                        help="local copied minds directory; the evaluator never connects to it as a service")
    parser.add_argument("--roles", required=True, help="comma-separated member=role pairs; names are not reported")
    args = parser.parse_args(argv)
    try:
        report = evaluate_minds_root(args.minds_root, roles=parse_roles(args.roles))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
