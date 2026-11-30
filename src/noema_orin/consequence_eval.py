"""Bounded, Controller-local offline Stage 1 evaluation. No selection or writes.

Inputs are private host-local telemetry. Only fixed-key aggregate reports may leave
this module. A scope is (profile, world, genesis, protocol, controller, player),
verified by the caller, never synthesized from a path or public readiness.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import gzip
import json
import math
from pathlib import Path

from .consequence import BUDGETS, ConsequenceModel, DEFAULT_MAX_KEYS, NOT_COMPUTABLE
from .transitions import SCHEMA_VERSION, OUTCOME_KIND, _rows, about_action, iter_labelled

MAX_INPUT_BYTES = 160 * 1024 * 1024
MAX_ROWS = 100_000
# Deliberately finite: arbitrary action strings are private input, not report keys.
REPORT_VERBS = frozenset(('WAIT', 'MOVE', 'INSPECT', 'HARVEST', 'CONVERT', 'REFINE',
                         'REPAIR', 'RESTORE', 'REMEDIATE', 'CRAFT', 'TRADE', 'TRANSFER',
                         'CONTRACT_POST', 'CONTRACT_ACCEPT', 'RECONSTRUCT', 'SAY'))


@dataclass
class EvaluationTurn:
    session: str
    turn: int
    timestamp: float
    scope: tuple | None
    version: int
    labelled: tuple


def _number(value):
    return type(value) in (float, int) and math.isfinite(value)


def _mean(values):
    return sum(values) / len(values) if values else NOT_COMPUTABLE


def _known(row):
    outcome = row.labelled[3]
    return (isinstance(outcome, dict) and type(outcome.get('ok')) is bool
            and about_action(outcome))


def _observation_valid(obs):
    if not isinstance(obs, dict):
        return False
    for field in ('resources', 'location'):
        if field in obs and not isinstance(obs[field], dict):
            return False
    return all(value is None or _number(value)
               for key, value in obs.get('resources', {}).items() if key in BUDGETS)


def _scope_consistent(obs, scope):
    fields = ('profile', 'world_id', 'genesis_id', 'protocol_version', 'controller_id', 'self')
    return (all(key not in obs or obs[key] == value for key, value in zip(fields, scope))
            and ('world' not in obs or obs['world'] == scope[1]))


def _scope_valid(scope):
    return (isinstance(scope, tuple) and len(scope) == 6
            and all(isinstance(s, str) and 0 < len(s) <= 160 for s in scope))


def evaluate(rows, *, holdout_fraction=.25, min_support=5, max_keys=DEFAULT_MAX_KEYS):
    """Fit the existing model once on earlier complete sessions, score later ones.

    A shared timestamp boundary, interleaved sessions, unknown scope or mixed
    versions fails closed. Duplicate keys have weight one, conflicts weight zero.
    No evaluation row is fed back to fit/observe. Baseline is training rejection
    prevalence, evaluated on precisely the model's scored subset.
    """
    if not 0 < holdout_fraction < 1 or not 1 <= min_support <= MAX_ROWS:
        raise ValueError('invalid evaluation limits')
    if not 3 <= max_keys <= DEFAULT_MAX_KEYS:
        raise ValueError('invalid model key bound')
    report = dict(label='INFERRED', status=NOT_COMPUTABLE, reason='insufficient_sessions',
                  train_turns=0, evaluation_turns=0, quarantined_turns=0,
                  duplicate_turns=0, model_keys=0, predicted=0, abstained=0,
                  scored=0, known_outcomes=0, unknown_outcomes=0,
                  known_label_coverage=NOT_COMPUTABLE, brier=NOT_COMPUTABLE,
                  baseline_brier=NOT_COMPUTABLE, room_brier=NOT_COMPUTABLE,
                  budget_mae={}, by_verb={}, calibration=[], support_histogram={},
                  rollout_metrics=NOT_COMPUTABLE)
    unique, conflicts = {}, set()
    for count, row in enumerate(rows, 1):
        if count > MAX_ROWS:
            report['reason'] = 'input_bound'
            return report
        if (not isinstance(row, EvaluationTurn) or not _scope_valid(row.scope)
                or type(row.version) is not int or row.version != SCHEMA_VERSION or not _number(row.timestamp)
                or not isinstance(row.session, str) or not row.session
                or type(row.turn) is not int or row.turn < 0
                or not isinstance(row.labelled, tuple) or len(row.labelled) != 4
                or not _observation_valid(row.labelled[0])
                or not _scope_consistent(row.labelled[0], row.scope)
                or not isinstance(row.labelled[1], dict)
                or (row.labelled[2] is not None and
                    (not _observation_valid(row.labelled[2])
                     or not _scope_consistent(row.labelled[2], row.scope)))):
            report['reason'] = 'incompatible_or_missing_metadata'
            return report
        key = (row.session, row.turn)
        if key in unique:
            report['duplicate_turns'] += 1
            if unique[key] != row:
                conflicts.add(key)
                if unique[key].timestamp != row.timestamp:
                    report['reason'] = 'ambiguous_session_times'
                    return report
        else:
            unique[key] = row
    if len({row.scope for row in unique.values()}) > 1:
        report['reason'] = 'scope_mismatch'
        return report
    report['quarantined_turns'] = len(conflicts)
    sessions = defaultdict(list)
    # Include conflicting timestamps in boundary checks before quarantining.
    for row in unique.values():
        sessions[row.session].append(row)
    ordered = sorted(sessions.values(), key=lambda group: min(r.timestamp for r in group))
    if len(ordered) < 2:
        return report
    cut = min(len(ordered) - 1, max(1, int(len(ordered) * (1 - holdout_fraction))))
    train_all = [r for group in ordered[:cut] for r in group]
    test_all = [r for group in ordered[cut:] for r in group]
    if max(r.timestamp for r in train_all) >= min(r.timestamp for r in test_all):
        report['reason'] = 'overlapping_session_times'
        return report
    train = sorted((r for r in train_all if (r.session, r.turn) not in conflicts),
                   key=lambda r: (r.timestamp, r.turn))
    test = [r for r in test_all if (r.session, r.turn) not in conflicts]
    # Unknown, outage and ambiguous labels teach neither rejection nor deltas.
    usable = [r for r in train if _known(r)]
    model = ConsequenceModel.fit((r.labelled for r in usable),
                                 min_support=min_support, max_keys=max_keys)
    baseline = _mean([float(not r.labelled[3]['ok']) for r in usable])
    errors, base_errors, rooms = [], [], []
    budgets = defaultdict(list)
    verbs = defaultdict(lambda: dict(turns=0, predicted=0, abstained=0, scored=0, unknown=0))
    verb_errors, verb_base_errors = defaultdict(float), defaultdict(float)
    scored_sessions = defaultdict(set)
    supports, bins = Counter(), defaultdict(list)
    for row in test:
        obs, action, after, outcome = row.labelled
        raw_verb = str(action.get('action', '')).upper()
        verb = raw_verb if raw_verb in REPORT_VERBS else 'OTHER'
        counts = verbs[verb]
        counts['turns'] += 1
        prediction = model.predict(obs, action)
        p = prediction['rejected_p']
        predicted = _number(p)
        counts['predicted' if predicted else 'abstained'] += 1
        supports[str(prediction['support'])] += 1
        if not _known(row):
            counts['unknown'] += 1
            continue
        if predicted:
            target = float(not outcome['ok'])
            error = (p - target) ** 2
            errors.append(error)
            verb_errors[verb] += error
            if _number(baseline):
                base_error = (baseline - target) ** 2
                base_errors.append(base_error)
                verb_base_errors[verb] += base_error
            counts['scored'] += 1
            scored_sessions[verb].add(row.session)
            bins[min(9, int(p * 10))].append((p, target))
        if not isinstance(after, dict):
            continue
        a, b = obs.get('location', {}).get('room_id'), after.get('location', {}).get('room_id')
        p_room = prediction['room_changes_p']
        if a is not None and b is not None and _number(p_room):
            rooms.append((p_room - float(a != b)) ** 2)
        deltas = prediction['budget_delta']
        if isinstance(deltas, dict):
            for budget in BUDGETS:
                before = obs.get('resources', {}).get(budget)
                following = after.get('resources', {}).get(budget)
                delta = deltas.get(budget)
                if all(_number(v) for v in (before, following, delta)):
                    budgets[budget].append(abs(delta - (following - before)))
    report.update(status='SCORED', reason='chronological_whole_session_holdout',
                  train_turns=len(train), training_labelled=len(usable), evaluation_turns=len(test),
                  train_sessions=cut, evaluation_sessions=len(ordered)-cut, model_keys=model.key_count,
                  prediction_coverage=(sum(v['predicted'] for v in verbs.values()) / len(test)
                                       if test else NOT_COMPUTABLE),
                  brier=_mean(errors), baseline_brier=_mean(base_errors), room_brier=_mean(rooms),
                  room_scored=len(rooms), budget_mae={k: _mean(v) for k, v in sorted(budgets.items())},
                  budget_scored={k: len(v) for k, v in sorted(budgets.items())},
                  by_verb=dict(sorted(verbs.items())), support_histogram=dict(sorted(supports.items())),
                  calibration=[dict(bin=k, count=len(v), predicted=_mean([x[0] for x in v]),
                                    observed=_mean([x[1] for x in v])) for k, v in sorted(bins.items())])
    for field, key in (('predicted', 'predicted'), ('abstained', 'abstained'),
                       ('scored', 'scored'), ('unknown_outcomes', 'unknown')):
        report[field] = sum(v[key] for v in verbs.values())
    known = report['known_outcomes'] = len(test) - report['unknown_outcomes']
    report['known_label_coverage'] = report['scored'] / known if known else NOT_COMPUTABLE
    for verb, counts in verbs.items():
        known = counts['known_outcomes'] = counts['turns'] - counts['unknown']
        scored = counts['scored']
        counts['coverage'] = counts['predicted'] / counts['turns']
        counts['known_label_coverage'] = scored / known if known else NOT_COMPUTABLE
        counts['scored_sessions'] = len(scored_sessions[verb])
        if verb == 'OTHER':
            counts['screening_status'] = 'NOT_APPLICABLE'
        else:
            enough = scored >= 30 and counts['scored_sessions'] >= 5 and scored * 5 >= known * 4
            counts['screening_status'] = 'MEETS_EVIDENCE_FLOOR' if enough else 'INSUFFICIENT_EVIDENCE'
        counts['brier'] = verb_errors[verb] / scored if scored else NOT_COMPUTABLE
        counts['baseline_brier'] = (verb_base_errors[verb] / scored
                                    if scored and _number(baseline) else NOT_COMPUTABLE)
    if not errors and not rooms and not budgets:
        report.update(status=NOT_COMPUTABLE, reason='no_scoreable_predictions')
    return report


def load_local(mind: Path):
    """Read one local Controller directory, joining through existing iter_labelled.

    Metadata omitted by legacy logs is NOT repaired from configuration. Such
    inputs produce NOT_COMPUTABLE. No fleet globbing or network access exists.
    Duplicate outcome receipts are conservatively unknown, even if identical.
    """
    paths = sorted(Path(mind).glob('transitions-*.jsonl.gz'))
    live = Path(mind) / 'transitions.jsonl'
    if live.exists():
        paths.append(live)
    before = [(p, p.stat().st_size, p.stat().st_mtime_ns) for p in paths]
    byte_count = 0
    for path in paths:
        if path.is_symlink():
            raise ValueError('invalid_input')
        opener = gzip.open if path.suffix == '.gz' else open
        with opener(path, 'rt', encoding='utf-8') as stream:
            while True:
                line = stream.readline(MAX_INPUT_BYTES + 1)
                if not line:
                    break
                byte_count += len(line.encode())
                if byte_count > MAX_INPUT_BYTES:
                    raise ValueError('input_bound')
                try:
                    parsed = json.loads(line)
                except ValueError:
                    continue  # existing reader permits torn lines
                if isinstance(parsed, dict) and parsed.get('v') != SCHEMA_VERSION:
                    raise ValueError('incompatible_version')
    raw, size = [], 0
    for row in _rows(Path(mind)):
        size += len(json.dumps(row).encode())
        if size > MAX_INPUT_BYTES or len(raw) >= MAX_ROWS:
            raise ValueError('input_bound')
        raw.append(row)
    turns = [r for r in raw if r.get('kind') != OUTCOME_KIND]
    outcomes = Counter((r.get('session'), r.get('turn')) for r in raw if r.get('kind') == OUTCOME_KIND)
    labelled = iter_labelled(Path(mind))
    result = []
    for meta in turns:
        values = next(labelled, None)
        if values is None or values[:2] != (meta.get('obs'), meta.get('action')):
            raise ValueError('input_changed')
        obs, action, after, outcome = values
        if outcomes[(meta.get('session'), meta.get('turn'))] != 1:
            outcome = None
        # Only explicitly observed fields qualify. Current legacy logs normally abstain.
        scope = tuple(obs.get(k) for k in ('profile', 'world_id', 'genesis_id',
                                          'protocol_version', 'controller_id', 'self'))
        if after is not None and any(after.get(k) != obs.get(k) for k in
                                     ('profile', 'world_id', 'genesis_id', 'protocol_version', 'controller_id', 'self')):
            after = None
        result.append(EvaluationTurn(meta.get('session'), meta.get('turn'), meta.get('ts'),
                                     scope, meta.get('v'), (obs, action, after, outcome)))
    if next(labelled, None) is not None:
        raise ValueError('input_changed')
    after_paths = sorted(Path(mind).glob('transitions-*.jsonl.gz'))
    if live.exists():
        after_paths.append(live)
    if before != [(p, p.stat().st_size, p.stat().st_mtime_ns) for p in after_paths]:
        raise ValueError('input_changed')
    return result
