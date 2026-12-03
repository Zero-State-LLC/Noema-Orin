#!/usr/bin/env python3
"""Run the controlled offline Controller-local persistent-agency & consequence ablation (#194 / M3)."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from noema_orin.consequence_eval import run_consequence_ablation


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--min-support", type=int, default=5)
    args = parser.parse_args(argv)
    report = run_consequence_ablation(min_support=args.min_support)
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
