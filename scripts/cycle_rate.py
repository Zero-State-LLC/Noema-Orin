#!/usr/bin/env python3
"""CW-2 (#424): world-clock measures from the fleet's transition logs, per wall-time window. Offline, TELEMETRY.

Example, the CW-3 before/after comparison on the Orin:

    ~/noema-players/.venv/bin/python scripts/cycle_rate.py --minds-root ~/noema-players \\
        --window 2026-12-09T18:00Z 2026-12-10T18:00Z --window 2026-12-10T19:00Z 2026-12-11T19:00Z \\
        --exclude 2026-12-10T18:00Z 2026-12-10T19:00Z
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from noema_orin.cycle_rate import FLEET, load_turns, measure, parse_time  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--minds-root", type=Path, default=Path.home() / "noema-players")
    parser.add_argument("--members", default=",".join(FLEET), help="comma-separated (default: m01-m06,maint)")
    parser.add_argument("--window", nargs=2, action="append", required=True, metavar=("START", "END"),
                        help="ISO 8601 with a zone, or epoch seconds; repeat for before/after")
    parser.add_argument("--exclude", nargs=2, action="append", default=[], metavar=("START", "END"),
                        help="an interval to leave out, such as a restart; repeatable")
    args = parser.parse_args(argv)
    members = tuple(m.strip() for m in args.members.split(",") if m.strip())
    exclude = [(parse_time(a), parse_time(b)) for a, b in args.exclude]
    turns = load_turns(args.minds_root, members)
    windows = [measure(turns, parse_time(a), parse_time(b), exclude=exclude) for a, b in args.window]
    seen = {t["member"] for t in turns}
    print(json.dumps({"label": "TELEMETRY", "members": list(members),
                      "members_without_logs": [m for m in members if m not in seen],
                      "windows": windows}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
