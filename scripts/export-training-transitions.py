#!/usr/bin/env python3
"""Write one Controller's accepted-outcome transitions, stripped of other Players' content (T-11, #404).

Writes a new private gzip JSONL file and prints counts only. Moving the file off the device, and
training on it, are separate owner decisions (D-079, O-2). See `noema_orin.training_export`.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from noema_orin.training_export import export_accepted  # noqa: E402

KNOWN_REASONS = ("output_exists", "output_inside_mind")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mind', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--newest-segments', type=int, default=None)
    args = parser.parse_args(argv)
    try:
        counts = export_accepted(args.mind, args.out, newest_segments=args.newest_segments)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, EOFError, RecursionError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) and str(exc) in KNOWN_REASONS else 'input_unavailable_or_invalid'
        print(json.dumps({'label': 'TELEMETRY', 'status': 'NOT_EXPORTED', 'reason': reason}))
        return 2
    print(json.dumps(counts, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
