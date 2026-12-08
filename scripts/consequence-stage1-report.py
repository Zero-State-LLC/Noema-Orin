#!/usr/bin/env python3
"""The D-121 Stage 1 consequence report on one Controller's real transition rows (T-11, #404).

Read-only. Streams one `mind/` directory, keeps only what the model reads, and prints aggregates:
the chronological holdout scored on chosen actions alone and again with free pre-flight labels in
training, plus whole-log outcome counts. `--combine` sums per-member outputs into fleet totals.
Never prints a path, a row, an identity or text from the log.
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from noema_orin.consequence import REJECT_AT  # noqa: E402
from noema_orin.consequence_eval import (  # noqa: E402
    UNOBSERVED, combine_reports, evaluate, load_observed, log_summary)

ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, EOFError, RecursionError)


def _basis(rows):
    bases = {('missing' if not isinstance(r.scope, tuple) else
              'observed_world_and_self' if r.scope[0] == UNOBSERVED else 'full_scope') for r in rows}
    return bases.pop() if len(bases) == 1 else ('none' if not bases else 'mixed')


VARIANTS = ('chosen_only', 'with_free_labels')


def member_report(mind, *, newest_segments=None, holdout_fraction=.25, min_support=5, max_keys=2048,
                  sensitivity_holdout=None):
    rows = load_observed(mind, newest_segments=newest_segments)
    timestamps = [r.timestamp for r in rows if type(r.timestamp) in (int, float)]
    limits = dict(min_support=min_support, max_keys=max_keys)
    report = {
        'label': 'INFERRED', 'source_label': 'TELEMETRY', 'kind': 'consequence_stage1',
        'scope_basis': _basis(rows), 'turns_loaded': len(rows), 'reject_at': REJECT_AT,
        'holdout_fraction': holdout_fraction,
        'window': {'first_ts': int(min(timestamps)), 'last_ts': int(max(timestamps))} if timestamps else None,
        'sessions': len({r.session for r in rows}), 'log': log_summary(rows),
        'chosen_only': evaluate(rows, holdout_fraction=holdout_fraction, **limits),
        'with_free_labels': evaluate(rows, holdout_fraction=holdout_fraction, free_labels=True, **limits),
    }
    if sensitivity_holdout is not None:
        report['sensitivity'] = {
            'holdout_fraction': sensitivity_holdout,
            'chosen_only': evaluate(rows, holdout_fraction=sensitivity_holdout, **limits),
            'with_free_labels': evaluate(rows, holdout_fraction=sensitivity_holdout, free_labels=True, **limits)}
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--mind', type=Path)
    group.add_argument('--combine', type=Path, nargs='+', help='per-member outputs; the file stem names the member')
    parser.add_argument('--newest-segments', type=int, default=None)
    parser.add_argument('--holdout-fraction', type=float, default=.25)
    parser.add_argument('--min-support', type=int, default=5)
    parser.add_argument('--max-keys', type=int, default=2048)
    parser.add_argument('--sensitivity-holdout', type=float, default=None,
                        help='also score a second, larger chronological holdout from the same rows')
    args = parser.parse_args(argv)
    if args.combine:
        members = {}
        try:
            for path in args.combine:
                members[path.stem] = json.loads(path.read_text())
        except ERRORS:
            print(json.dumps({'label': 'INFERRED', 'status': 'NOT_COMPUTABLE', 'reason': 'input_unavailable_or_invalid'}))
            return 2
        fleet = {'label': 'INFERRED', 'source_label': 'TELEMETRY', 'kind': 'consequence_stage1_fleet',
                 'reject_at': REJECT_AT}
        for variant in VARIANTS:
            fleet[variant] = combine_reports({m: (r.get(variant) if isinstance(r, dict) else None) or {}
                                              for m, r in members.items()})
        sensitivity = {m: r.get('sensitivity') for m, r in members.items()
                       if isinstance(r, dict) and isinstance(r.get('sensitivity'), dict)}
        if sensitivity:
            fractions = {s.get('holdout_fraction') for s in sensitivity.values()}
            fleet['sensitivity'] = {'holdout_fraction': fractions.pop() if len(fractions) == 1 else 'mixed'}
            for variant in VARIANTS:
                fleet['sensitivity'][variant] = combine_reports({m: s.get(variant) or {}
                                                                 for m, s in sensitivity.items()})
        print(json.dumps(fleet, sort_keys=True, allow_nan=False))
        return 0
    try:
        report = member_report(args.mind, newest_segments=args.newest_segments,
                               holdout_fraction=args.holdout_fraction, min_support=args.min_support,
                               max_keys=args.max_keys, sensitivity_holdout=args.sensitivity_holdout)
    except ERRORS:
        # Never print paths, offending rows or exception strings from private input.
        report = {'label': 'INFERRED', 'status': 'NOT_COMPUTABLE', 'reason': 'input_unavailable_or_invalid'}
        print(json.dumps(report, sort_keys=True))
        return 2
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    return 0 if report['chosen_only']['status'] == 'SCORED' else 2


if __name__ == '__main__':
    raise SystemExit(main())
