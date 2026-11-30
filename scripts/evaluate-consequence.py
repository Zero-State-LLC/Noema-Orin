#!/usr/bin/env python3
"""Read one host-local Controller transition directory, emit sanitized aggregates."""
import argparse
import json
from pathlib import Path

from noema_orin.consequence_eval import evaluate, load_local


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mind', type=Path, required=True)
    parser.add_argument('--holdout-fraction', type=float, default=.25)
    parser.add_argument('--min-support', type=int, default=5)
    parser.add_argument('--max-keys', type=int, default=2048)
    args = parser.parse_args(argv)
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
