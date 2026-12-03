#!/usr/bin/env python3
"""Read one host-local Controller transition directory, or run the offline #194 consequence ablation."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from noema_orin.consequence_eval import evaluate, load_local, run_consequence_ablation


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mind', type=Path, default=None)
    parser.add_argument('--ablation', action='store_true',
                        help='run the controlled offline Controller-local consequence ablation (#194)')
    parser.add_argument('--holdout-fraction', type=float, default=.25)
    parser.add_argument('--min-support', type=int, default=5)
    parser.add_argument('--max-keys', type=int, default=2048)
    args = parser.parse_args(argv)
    if not args.ablation and args.mind is None:
        parser.error('one of --mind or --ablation is required')
    if args.ablation:
        try:
            report = run_consequence_ablation(min_support=args.min_support)
        except ValueError:
            report = {'label': 'INFERRED', 'status': 'NOT_COMPUTABLE', 'reason': 'invalid_min_support'}
            print(json.dumps(report, sort_keys=True, allow_nan=False))
            return 2
        print(json.dumps(report, sort_keys=True, allow_nan=False))
        return 0
    try:
        report = evaluate(load_local(args.mind), holdout_fraction=args.holdout_fraction,
                          min_support=args.min_support, max_keys=args.max_keys)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError,
            EOFError, RecursionError):
        # Never print paths, offending rows or exception strings from private input.
        report = {'label': 'INFERRED', 'status': 'NOT_COMPUTABLE',
                  'reason': 'input_unavailable_or_invalid', 'rollout_metrics': 'NOT_COMPUTABLE'}
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    return 0 if report['status'] == 'SCORED' else 2


if __name__ == '__main__':
    raise SystemExit(main())
