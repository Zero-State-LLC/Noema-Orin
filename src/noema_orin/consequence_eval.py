"""Bounded, Controller-local offline Stage 1 evaluation. No selection or writes.

Inputs are private host-local telemetry. Only fixed-key aggregate reports may leave
this module. A scope is (profile, world, genesis, protocol, controller, player),
verified by the caller, never synthesized from a path or public readiness.

T-11 (#404) adds, for the D-121 report on real rows: `load_observed`, a streaming
reader that keeps only what the model reads; `free_labels`, the engine's pre-flight
blocks as labelled refusals; per-verb confusion at the shadow's `REJECT_AT`; and
`combine_reports` for fleet totals. Production rows written before Phase II carry no
scope fields, so `load_observed` scopes them by the observed world and Player only and
marks every other part `UNOBSERVED`. Nothing is read from configuration or a path.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import re

from .consequence import (BUDGETS, ConsequenceModel, DEFAULT_MAX_KEYS, NOT_COMPUTABLE, REJECT_AT,
                          OFFER_KEYS, _action_of, _affordance, _arguments_of, features)
from .transitions import (LIVE_NAME, SCHEMA_VERSION, OUTCOME_KIND, _SEGMENT_RE, _rows, about_action,
                          iter_labelled)

MAX_INPUT_BYTES = 160 * 1024 * 1024
MAX_ROWS = 100_000
# Deliberately finite: arbitrary action strings are private input, not report keys.
REPORT_VERBS = frozenset(('WAIT', 'MOVE', 'INSPECT', 'HARVEST', 'CONVERT', 'REFINE',
                         'REPAIR', 'RESTORE', 'REMEDIATE', 'CRAFT', 'TRADE', 'TRANSFER',
                         'CONTRACT_POST', 'CONTRACT_ACCEPT', 'RECONSTRUCT', 'SAY',
                         # Engine verbs seen in the fleet's own rows (T-11, 2026-12-08).
                         'SUPPLY', 'RECHARGE', 'LOOK', 'BUILD', 'CONTEST_DECLARE', 'COMMEMORATE',
                         'ORG_OFFICE_ACT', 'ORG_CREATE', 'AGREEMENT_FORM'))
UNOBSERVED = 'UNOBSERVED'
SCOPE_FIELDS = ('profile', 'world_id', 'genesis_id', 'protocol_version', 'controller_id', 'self')
PREFLIGHT_FAILURE = 'PREFLIGHT_BLOCK'
CONFUSION_FIELDS = ('tp', 'fp', 'fn', 'tn', 'refused_known', 'refused_abstained', 'accepted_known')
_AFFORDANCE_FIELDS = ('action', 'verb', 'operation', 'target_id', 'target', 'available', 'requires') + OFFER_KEYS
_CODE_RE = re.compile(r'^[A-Z][A-Z0-9_]{1,40}$')
_REASON_RE = re.compile(r'^[a-z_]{1,64}$')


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


def _verb(name):
    raw = str(name or '').upper()
    return raw if raw in REPORT_VERBS else 'OTHER'


def _share(numerator, denominator):
    return numerator / denominator if denominator else NOT_COMPUTABLE


def _rates(counts):
    """Precision and recall of a veto at `REJECT_AT`, and its reach, from confusion counts."""
    tp, fp, fn = counts['tp'], counts['fp'], counts['fn']
    return dict(precision=_share(tp, tp + fp), recall=_share(tp, tp + fn),
                preventable_share=_share(tp, counts['refused_known']),
                false_veto_share=_share(fp, counts['accepted_known']))


def evaluate(rows, *, holdout_fraction=.25, min_support=5, max_keys=DEFAULT_MAX_KEYS, free_labels=False):
    """Fit the existing model once on earlier complete sessions, score later ones.

    A shared timestamp boundary, interleaved sessions, unknown scope or mixed
    versions fails closed. Duplicate keys have weight one, conflicts weight zero.
    No evaluation row is fed back to fit/observe. Baseline is training rejection
    prevalence, evaluated on precisely the model's scored subset.

    `free_labels=True` also folds each training observation's pre-flight blocks
    (`free_labels()`) into the fit. They are never scored, never taken from the
    holdout, and never change the baseline. Confusion counts use the shadow's own
    `REJECT_AT`; they measure a veto that does not exist and set no threshold.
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
                  rollout_metrics=NOT_COMPUTABLE, confusion=NOT_COMPUTABLE,
                  free_labels=dict(enabled=bool(free_labels), training_labels=0, by_code={}, by_verb={}))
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
    if free_labels:
        label_codes, label_verbs = Counter(), Counter()

        def with_free_labels():
            for r in train:  # chronological, as without free labels
                if _known(r):
                    yield r.labelled
                for action, outcome in _preflight_labels(r.labelled[0]):
                    label_codes[outcome['code']] += 1
                    label_verbs[_verb(action['action'])] += 1
                    yield r.labelled[0], action, None, outcome

        model = ConsequenceModel.fit(with_free_labels(), min_support=min_support, max_keys=max_keys)
        report['free_labels'].update(training_labels=sum(label_codes.values()),
                                     by_code=dict(sorted(label_codes.items())),
                                     by_verb=dict(sorted(label_verbs.items())))
    else:
        model = ConsequenceModel.fit((r.labelled for r in usable),
                                     min_support=min_support, max_keys=max_keys)
    baseline = _mean([float(not r.labelled[3]['ok']) for r in usable])
    errors, base_errors, rooms = [], [], []
    budgets = defaultdict(list)
    verbs = defaultdict(lambda: dict(turns=0, predicted=0, abstained=0, scored=0, unknown=0,
                                     **dict.fromkeys(CONFUSION_FIELDS, 0)))
    verb_errors, verb_base_errors = defaultdict(float), defaultdict(float)
    scored_sessions = defaultdict(set)
    supports, bins = Counter(), defaultdict(list)
    for row in test:
        obs, action, after, outcome = row.labelled
        verb = _verb(action.get('action', ''))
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
        refused = not outcome['ok']
        counts['refused_known' if refused else 'accepted_known'] += 1
        if not predicted and refused:
            counts['refused_abstained'] += 1
        if predicted:
            counts[('tp' if refused else 'fp') if p >= REJECT_AT else ('fn' if refused else 'tn')] += 1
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
        counts.update(_rates(counts))
    confusion = {field: sum(v[field] for v in verbs.values()) for field in CONFUSION_FIELDS}
    report['confusion'] = dict(reject_at=REJECT_AT, **confusion, **_rates(confusion))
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


# ---- T-11 (#404): the D-121 report on real rows ----

def _names(aff):
    return {str(aff.get(k) or '').upper() for k in ('action', 'verb', 'operation')} - {''}


def free_labels(obs):
    """The engine's pre-flight blocks in one observation, as labelled refusals (R12).

    An affordance advertised `available: false` is refused before it reaches the
    world, so its label is free. The code is `BUDGET_EXCEEDED` when the model's own
    key reads its stated requirements as unmet, else `INVALID_PROPOSAL`; both are
    INFERRED and carry `failure: PREFLIGHT_BLOCK`. A block is skipped when the model
    could not key it to this affordance: a non-string target, or an earlier
    affordance for the same command and the same offer keys (`OFFER_KEYS`) that
    would shadow it. Each label's action carries the offer keys as its arguments,
    so SUPPLY storage is keyed by the storage offer, not the energy one before it.
    """
    out = []
    affordances = obs.get('affordances') if isinstance(obs, dict) else None
    for aff in affordances if isinstance(affordances, list) else []:
        if not isinstance(aff, dict) or aff.get('available') is not False:
            continue
        name = next((str(aff.get(k)).upper() for k in ('action', 'verb', 'operation') if aff.get(k)), '')
        target = aff.get('target_id')
        if not name or (target is None and aff.get('target') is not None):
            continue
        if target is not None and not isinstance(target, str):
            continue
        offer = {k: aff[k] for k in OFFER_KEYS if k in aff}
        if _affordance(obs, name, target, offer) is not aff:
            continue
        code = 'BUDGET_EXCEEDED' if features(obs, name, target, offer)[2] == 'unmet' else 'INVALID_PROPOSAL'
        out.append(({'action': name, 'target_id': target, 'arguments': offer},
                    {'ok': False, 'code': code, 'failure': PREFLIGHT_FAILURE}))
    return out


_preflight_labels = free_labels  # `evaluate` has a parameter of the same name


def model_view(obs, action=None):
    """Only what the model, the evaluator and `free_labels` read from an observation.

    With `action`, the view keeps every affordance that could key that command or a
    pre-flight block, and the room's entity ids those commands target. Without it
    (a next observation), budgets, room and scope only. Predictions, keys and free
    labels on a view equal those on the full observation; text never enters it.
    """
    if not isinstance(obs, dict):
        return obs
    view = {k: obs[k] for k in SCOPE_FIELDS + ('world',) if k in obs}
    if 'resources' in obs:
        resources = obs['resources']
        view['resources'] = dict(resources) if isinstance(resources, dict) else resources
    location = obs.get('location')
    if 'location' in obs and not isinstance(location, dict):
        view['location'] = location
    elif isinstance(location, dict):
        view['location'] = {k: location[k] for k in ('room_id',) if k in location}
    if action is None:
        return view
    name, target_id = _action_of(action)
    affordances = obs.get('affordances')
    affordances = [a for a in affordances if isinstance(a, dict)] if isinstance(affordances, list) else []
    wanted = {name} | {n for a in affordances if a.get('available') is False for n in _names(a)}
    kept = [{k: a[k] for k in _AFFORDANCE_FIELDS if k in a} for a in affordances if _names(a) & wanted]
    if kept:
        view['affordances'] = kept
    if isinstance(location, dict):
        targets = {target_id} | {a.get('target_id') for a in kept if isinstance(a.get('target_id'), str)}
        entities = location.get('entities')
        view['location']['entities'] = [
            {'entity_id': e.get('entity_id')} for e in (entities if isinstance(entities, list) else [])
            if isinstance(e, dict) and e.get('entity_id') in targets]
    return view


def _observed_scope(obs):
    if not isinstance(obs, dict):
        return None
    if any(k in obs for k in SCOPE_FIELDS[:-1]):
        return tuple(obs.get(k) for k in SCOPE_FIELDS)
    world, player = obs.get('world'), obs.get('self')
    if isinstance(world, str) and world and isinstance(player, str) and player:
        return (UNOBSERVED, world, UNOBSERVED, UNOBSERVED, UNOBSERVED, player)
    return None


def _snapshot_rows(mind, newest_segments):
    """Parsed rows from the segments, then the live file up to its size at open.

    Segments are opened before the live file, so a rotation while reading can drop
    rows but never repeats them; a segment pruned before it is opened is skipped.
    """
    mind = Path(mind)
    names = sorted(p.name for p in mind.iterdir() if _SEGMENT_RE.match(p.name))
    if newest_segments is not None:
        names = names[-newest_segments:] if newest_segments > 0 else []
    streams = []
    try:
        for name in names:
            if (mind / name).is_symlink():
                raise ValueError('invalid_input')
            try:
                streams.append(gzip.open(mind / name, 'rb'))
            except FileNotFoundError:
                continue
        live, limit = mind / LIVE_NAME, None
        if live.is_symlink():
            raise ValueError('invalid_input')
        try:
            streams.append(live.open('rb'))
            limit = os.fstat(streams[-1].fileno()).st_size
        except FileNotFoundError:
            pass
        for index, stream in enumerate(streams):
            budget = limit if limit is not None and index == len(streams) - 1 else None
            for line in stream:
                if budget is not None:
                    budget -= len(line)
                    if budget < 0:
                        break
                try:
                    row = json.loads(line)
                except ValueError:
                    continue  # a torn line
                if not isinstance(row, dict):
                    continue
                if row.get('v') != SCHEMA_VERSION:
                    raise ValueError('incompatible_version')
                yield row
    finally:
        for stream in streams:
            stream.close()


def _lean_action(action):
    """A logged command with only what the model reads: action, target and the offer keys among its arguments."""
    if not isinstance(action, dict):
        return action
    lean = {k: action.get(k) for k in ('action', 'target_id')}
    arguments = action.get('arguments')
    offer = {k: arguments[k] for k in OFFER_KEYS if k in arguments} if isinstance(arguments, dict) else {}
    if offer:
        lean['arguments'] = offer
    return lean


def load_observed(mind, *, newest_segments=None, max_rows=MAX_ROWS):
    """Stream one Controller's log into `EvaluationTurn`s whose observations are `model_view`s.

    One pass; memory grows with the number of turns, not their size. Rows with full
    scope metadata keep it exactly as written. Rows without it are scoped by the
    observed `world` and `self` only, the other parts `UNOBSERVED`; rows with neither
    get no scope, so `evaluate` fails closed. Two receipts for one turn make its
    outcome unknown, as in `load_local`. Identical affordance and entity lists are held
    once and shared between views; nothing downstream mutates a view.
    """
    turns, receipts, outcomes, prev, shared = [], Counter(), {}, None, {}

    def share(value):
        digest = hashlib.sha256(json.dumps(value, sort_keys=True, default=repr).encode()).digest()
        return shared.setdefault(digest, value)

    def close(entry, after):
        session, turn, ts, version, obs, action = entry
        view = model_view(obs, action) if isinstance(obs, dict) else obs
        if isinstance(view, dict):
            if isinstance(view.get('affordances'), list):
                view['affordances'] = share(view['affordances'])
            location = view.get('location')
            if isinstance(location, dict) and isinstance(location.get('entities'), list):
                location['entities'] = share(location['entities'])
        turns.append([session, turn, ts, version, _observed_scope(obs), view, action,
                      model_view(after) if isinstance(after, dict) else None])

    for row in _snapshot_rows(mind, newest_segments):
        if row.get('kind') == OUTCOME_KIND:
            key = (row.get('session'), row.get('turn'))
            receipts[key] += 1
            outcomes[key] = {k: row[k] for k in ('ok', 'code', 'failure') if k in row}
            if len(receipts) > max_rows:
                raise ValueError('input_bound')
            continue
        action = _lean_action(row.get('action'))
        entry = (row.get('session'), row.get('turn'), row.get('ts'), row.get('v'), row.get('obs'), action)
        if prev is not None:
            follows = entry[0] == prev[0] and isinstance(prev[1], int) and entry[1] == prev[1] + 1
            close(prev, entry[4] if follows else None)
        prev = entry
        if len(turns) >= max_rows:
            raise ValueError('input_bound')
    if prev is not None:
        close(prev, None)
    result = []
    for session, turn, ts, version, scope, obs, action, after in turns:
        key = (session, turn)
        outcome = outcomes.get(key) if receipts[key] == 1 else None
        result.append(EvaluationTurn(session, turn, ts, scope, version, (obs, action, after, outcome)))
    return result


def log_summary(rows):
    """Whole-log outcome counts, refusal codes by verb, and the reach of free labels. Aggregates only."""
    out = dict(turns=0, accepted=0, refused=0, world_failure=0, unknown=0)
    codes, by_verb, advertised, refused_by = Counter(), defaultdict(Counter), Counter(), Counter()
    labels = Counter()
    for row in rows:
        obs, action, _after, outcome = row.labelled
        out['turns'] += 1
        name, target = _action_of(action) if isinstance(action, dict) else ('', None)
        flag = features(obs, name, target, _arguments_of(action))[1] if isinstance(obs, dict) and name else 'unknown'
        advertised[flag] += 1
        for _action, label in free_labels(obs):
            labels[label['code']] += 1
        if not isinstance(outcome, dict) or type(outcome.get('ok')) is not bool:
            out['unknown'] += 1
        elif outcome['ok']:
            out['accepted'] += 1
        elif not about_action(outcome):
            out['world_failure'] += 1
        else:
            out['refused'] += 1
            code = str(outcome.get('code') or '')
            code = code if _CODE_RE.match(code) else 'OTHER'
            codes[code] += 1
            by_verb[_verb(name)][code] += 1
            refused_by[flag] += 1
    out.update(refusal_codes=dict(sorted(codes.items())),
               refusals_by_verb={v: dict(sorted(c.items())) for v, c in sorted(by_verb.items())},
               chosen_advertised=dict(sorted(advertised.items())),
               refused_by_advertised=dict(sorted(refused_by.items())),
               free_labels_in_observations=dict(sorted(labels.items())))
    return out


_TOTAL_FIELDS = ('train_turns', 'evaluation_turns', 'predicted', 'abstained', 'scored',
                 'known_outcomes', 'unknown_outcomes', 'quarantined_turns', 'duplicate_turns')
_VERB_FIELDS = ('turns', 'predicted', 'abstained', 'scored', 'unknown', 'known_outcomes') + CONFUSION_FIELDS


def _count(value):
    return value if type(value) is int and value >= 0 else 0


def combine_reports(reports):
    """Fleet totals from per-member `evaluate` reports: summed counts, scored-weighted Brier scores.

    Each member keeps its own table (#194), so pooling is over reports, never rows.
    A member that is not SCORED is listed with its reason and contributes nothing.
    """
    scored = sorted(m for m, r in reports.items() if isinstance(r, dict) and r.get('status') == 'SCORED')
    failed = {}
    for member, report in sorted(reports.items()):
        if member not in scored:
            reason = str(report.get('reason') if isinstance(report, dict) else '')
            failed[member] = reason if _REASON_RE.match(reason) else 'other'
    totals, confusion = Counter(), Counter()
    verbs, labels, label_codes, label_verbs = defaultdict(Counter), Counter(), Counter(), Counter()
    pooled = defaultdict(lambda: [0.0, 0, 0.0, 0])  # brier sum, its weight, baseline sum, its weight
    enabled = False
    for member in scored:
        report = reports[member]
        for field in _TOTAL_FIELDS:
            totals[field] += _count(report.get(field))
        if isinstance(report.get('confusion'), dict):
            for field in CONFUSION_FIELDS:
                confusion[field] += _count(report['confusion'].get(field))
        rows = [(None, report)] + [(_verb(v), c) for v, c in (report.get('by_verb') or {}).items()
                                   if isinstance(c, dict)]
        for verb, counts in rows:
            weight = _count(counts.get('scored'))
            if verb is not None:
                for field in _VERB_FIELDS:
                    verbs[verb][field] += _count(counts.get(field))
            sums = pooled[verb]
            if _number(counts.get('brier')) and weight:
                sums[0] += counts['brier'] * weight
                sums[1] += weight
            if _number(counts.get('baseline_brier')) and weight:
                sums[2] += counts['baseline_brier'] * weight
                sums[3] += weight
        free = report.get('free_labels') if isinstance(report.get('free_labels'), dict) else {}
        enabled = enabled or free.get('enabled') is True
        labels['training_labels'] += _count(free.get('training_labels'))
        for code, n in (free.get('by_code') or {}).items():
            label_codes[code if code in ('BUDGET_EXCEEDED', 'INVALID_PROPOSAL') else 'OTHER'] += _count(n)
        for verb, n in (free.get('by_verb') or {}).items():
            label_verbs[_verb(verb)] += _count(n)

    def brier(verb):
        b, bw, base, basew = pooled[verb]
        return dict(brier=b / bw if bw else NOT_COMPUTABLE, baseline_brier=base / basew if basew else NOT_COMPUTABLE)

    by_verb = {}
    for verb, counts in sorted(verbs.items()):
        by_verb[verb] = dict(counts, **brier(verb), **_rates(counts))
    confusion = dict.fromkeys(CONFUSION_FIELDS, 0) | dict(confusion)
    return dict(label='INFERRED', members_scored=scored, members_not_computable=failed,
                **{f: totals[f] for f in _TOTAL_FIELDS}, **brier(None),
                confusion=dict(reject_at=REJECT_AT, **confusion, **_rates(confusion)),
                by_verb=by_verb,
                free_labels=dict(enabled=enabled, training_labels=labels['training_labels'],
                                 by_code=dict(sorted(label_codes.items())),
                                 by_verb=dict(sorted(label_verbs.items()))))


# ---- Controlled Controller-local Consequence Ablation Harness (#194 / M3) ----

def _rank_with_consequence(model: ConsequenceModel, canonical: dict, candidates: list[dict]) -> tuple[dict, bool, dict]:
    """Rank advertised candidates using only Controller-local `ConsequenceModel` estimates.

    Returns `(chosen_candidate, used_model, prediction)`. Never fabricates actions or overrides
    world rules; abstains cleanly when all candidates have `NOT_COMPUTABLE` predictions.
    """
    scored: list[tuple[float, int, dict, dict]] = []
    any_inferred = False
    for idx, cand in enumerate(candidates):
        pred = model.predict(canonical, cand)
        p_rej = pred.get('rejected_p')
        if pred.get('label') == 'INFERRED' and _number(p_rej):
            any_inferred = True
            # Lower rejection probability ranks higher; slight energy-preservation tie-break.
            deltas = pred.get('budget_delta') if isinstance(pred.get('budget_delta'), dict) else {}
            e_delta = deltas.get('energy', 0.0)
            e_bonus = 0.02 * float(e_delta) if _number(e_delta) else 0.0
            score = (1.0 - float(p_rej)) + e_bonus
        else:
            score = 0.5  # neutral when NOT_COMPUTABLE
        scored.append((score, -idx, cand, pred))
    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    _, _, best, best_pred = scored[0]
    return best, any_inferred, best_pred


def _run_ablation_scenario(
    *,
    name: str,
    expected_polarity: str,
    train_history: list[tuple[dict, dict, dict, dict]],
    eval_turns: list[dict],
    min_support: int = 5,
) -> dict:
    """Run (a) stateless_baseline, (b) memory_and_goals, (c) memory_goals_consequence on one scenario."""
    import tempfile
    from types import SimpleNamespace as NS

    from .agenda import AgendaManager, AgendaStep
    from .memory import Memory
    from .outcome_memory import OutcomeJournal, compute_useful_outcomes

    model = ConsequenceModel.fit(train_history, min_support=min_support)
    policies = ('stateless_baseline', 'memory_and_goals', 'memory_goals_consequence')
    results: dict[str, dict] = {}

    for policy in policies:
        with tempfile.TemporaryDirectory(prefix=f'noema-ablation-{policy}-') as tmp:
            mind = Path(tmp)
            mem = Memory(mind)
            journal = OutcomeJournal(mind)
            agenda = AgendaManager(steps=[
                AgendaStep('REPAIR_INFRA', 'room.ablation', 'entity.relay-good', created_seq=1, expires_seq=500),
            ])
            try:
                completed_targets: set[str] = set()
                accepted = 0
                rejected = 0
                model_used_turns = 0
                model_abstained_turns = 0
                brier_errors: list[float] = []

                for step_i, spec in enumerate(eval_turns):
                    seq = 100 + step_i * 2
                    obs = dict(spec['obs'], sequence=seq)
                    candidates = list(spec['candidates'])

                    if policy == 'stateless_baseline':
                        chosen = candidates[0]
                    elif policy == 'memory_and_goals':
                        # Use Controller-local memory (skip already-completed targets) + active agenda target.
                        active = agenda.active_step(seq, observed_budgets=obs.get('resources'))
                        preferred = None
                        for c in candidates:
                            tid = str(c.get('target_id') or '')
                            if tid and tid in completed_targets:
                                continue
                            if active is not None and tid == active.target_id:
                                preferred = c
                                break
                        if preferred is None:
                            preferred = next(
                                (c for c in candidates if str(c.get('target_id') or '') not in completed_targets),
                                candidates[0],
                            )
                        chosen = preferred
                    else:
                        # Controller-local Memory + persistent Agenda + ConsequenceModel ranking.
                        unseen = [c for c in candidates if str(c.get('target_id') or '') not in completed_targets] or candidates
                        chosen, used_model, pred = _rank_with_consequence(model, obs, unseen)
                        if used_model:
                            model_used_turns += 1
                        else:
                            model_abstained_turns += 1
                        if pred.get('label') == 'INFERRED' and _number(pred.get('rejected_p')):
                            actual_ok = bool(spec['outcomes'][chosen['key']]['ok'])
                            brier_errors.append((float(pred['rejected_p']) - float(not actual_ok)) ** 2)

                    outcome_spec = spec['outcomes'][chosen['key']]
                    ok = bool(outcome_spec['ok'])
                    after = dict(outcome_spec['after'], sequence=seq + 1)
                    proposal = NS(action=chosen['action'], target_id=chosen.get('target_id'), arguments=dict(chosen.get('arguments') or {}))

                    journal.begin_session()
                    journal.note(obs, proposal)
                    turn_rec = NS(
                        proposal=proposal,
                        ok=ok,
                        failure=None if ok else 'ACTION_REJECTED',
                        reason=None if ok else 'REJECTED',
                        result=NS(
                            ok=ok,
                            observation=after,
                            settled=True,
                            raw={'ok': ok, 'settled': True},
                            error=None if ok else {'code': 'REJECTED'},
                        ),
                    )
                    journal.reconcile([turn_rec], mem, agenda)
                    if ok:
                        accepted += 1
                        if chosen.get('one_shot_done') and chosen.get('target_id'):
                            completed_targets.add(str(chosen['target_id']))
                    else:
                        rejected += 1

                uo = compute_useful_outcomes({'canonical_receipts': journal.canonical_receipts})
                n_turns = len(eval_turns)
                useful_count = int(uo['count'] or 0) if uo['status'] == 'OBSERVED' else 0
                results[policy] = {
                    'observed': {
                        'label': 'OBSERVED',
                        'turns': n_turns,
                        'accepted': accepted,
                        'rejected': rejected,
                        'useful_outcomes': uo,
                        'useful_rate': round(useful_count / n_turns, 4) if n_turns else 0.0,
                        'rejection_rate': round(rejected / n_turns, 4) if n_turns else 0.0,
                    },
                    'inferred': {
                        'label': 'INFERRED',
                        'model_used_turns': model_used_turns,
                        'model_abstained_turns': model_abstained_turns,
                        'chosen_brier': round(sum(brier_errors) / len(brier_errors), 4) if brier_errors else NOT_COMPUTABLE,
                    },
                }
            finally:
                mem.close()

    base_uo = results['stateless_baseline']['observed']['useful_rate']
    mg_uo = results['memory_and_goals']['observed']['useful_rate']
    mgc_uo = results['memory_goals_consequence']['observed']['useful_rate']
    lift_vs_stateless = round(mgc_uo - base_uo, 4)
    lift_vs_memory_goals = round(mgc_uo - mg_uo, 4)
    observed_polarity = (
        'POSITIVE' if lift_vs_memory_goals > 0 else ('NEGATIVE' if lift_vs_memory_goals < 0 else 'NEUTRAL')
    )
    return {
        'scenario': name,
        'expected_polarity': expected_polarity,
        'observed_polarity': observed_polarity,
        'model_keys': model.key_count,
        'policies': results,
        'comparison': {
            'label': 'INFERRED',
            'useful_rate_lift_vs_stateless': lift_vs_stateless,
            'useful_rate_lift_vs_memory_and_goals': lift_vs_memory_goals,
        },
    }


def run_consequence_ablation(*, min_support: int = 5) -> dict:
    """Run controlled offline Controller-local consequence ablations (#194).

    Compares (a) stateless_baseline, (b) memory_and_goals, (c) memory_goals_consequence across
    positive, neutral/cold-start, and negative/regime-shift scenarios. Preserves both positive
    and negative results honestly. Strictly Controller-local; never a competing world engine.
    """
    if type(min_support) is not int or not 1 <= min_support <= MAX_ROWS:
        raise ValueError('invalid min_support')
    def _obs(room: str, energy: int, *, cond_bad: int = 40, cond_good: int = 45, contract_open: bool = True) -> dict:
        return {
            'self': 'player.Rivet-Custodian',
            'world_id': 'world.ablation',
            'genesis_id': 'genesis.ablation',
            'location': {
                'room_id': room,
                'entities': [
                    {'entity_id': 'entity.relay-bad', 'entity_type': 'INFRASTRUCTURE', 'condition': cond_bad},
                    {'entity_id': 'entity.relay-good', 'entity_type': 'INFRASTRUCTURE', 'condition': cond_good},
                ],
                'exits': [],
            },
            'resources': {'energy': energy, 'attention': 8, 'compute': 6, 'storage': 10},
            'open_contracts': [{'contract_id': 'contract.ab.1', 'status': 'OPEN'}] if contract_open else [],
            'affordances': [
                {'action': 'REPAIR', 'target_id': 'entity.relay-bad', 'available': True},
                {'action': 'REPAIR', 'target_id': 'entity.relay-good', 'available': True},
                {'action': 'CONTRACT_FULFILL', 'target_id': 'contract.ab.1', 'available': True},
            ],
        }

    # Scenario 1 (POSITIVE): ConsequenceModel learns `entity.relay-bad` fails in room.noisy while `CONTRACT_FULFILL` succeeds.
    train_pos = []
    for _ in range(8):
        o = _obs('room.noisy', 4)
        train_pos.append((o, {'action': 'REPAIR', 'target_id': 'entity.relay-bad'}, _obs('room.noisy', 3), {'ok': False}))
        train_pos.append((o, {'action': 'CONTRACT_FULFILL', 'target_id': 'contract.ab.1'}, _obs('room.noisy', 3, contract_open=False), {'ok': True}))
    eval_pos = []
    for _ in range(6):
        o = _obs('room.noisy', 4)
        eval_pos.append({
            'obs': o,
            'candidates': [
                {'key': 'bad_repair', 'action': 'REPAIR', 'target_id': 'entity.relay-bad'},
                {'key': 'good_contract', 'action': 'CONTRACT_FULFILL', 'target_id': 'contract.ab.1'},
            ],
            'outcomes': {
                'bad_repair': {'ok': False, 'after': _obs('room.noisy', 3)},
                'good_contract': {'ok': True, 'after': _obs('room.noisy', 3, contract_open=False)},
            },
        })

    # Scenario 2 (NEUTRAL / COLD START): Insufficient support (< min_support) -> model abstains honestly, zero lift.
    train_cold = [
        (_obs('room.cold', 4), {'action': 'REPAIR', 'target_id': 'entity.relay-bad'}, _obs('room.cold', 3), {'ok': False}),
    ]
    eval_cold = []
    for _ in range(4):
        o = _obs('room.cold', 4)
        eval_cold.append({
            'obs': o,
            'candidates': [
                {'key': 'bad_repair', 'action': 'REPAIR', 'target_id': 'entity.relay-bad'},
                {'key': 'good_contract', 'action': 'CONTRACT_FULFILL', 'target_id': 'contract.ab.1'},
            ],
            'outcomes': {
                'bad_repair': {'ok': False, 'after': _obs('room.cold', 3)},
                'good_contract': {'ok': True, 'after': _obs('room.cold', 3, contract_open=False)},
            },
        })

    # Scenario 3 (NEGATIVE / REGIME SHIFT): World conditions invert after training; frozen prior hurts until refit.
    train_shift = []
    for _ in range(8):
        o = _obs('room.shift', 4)
        train_shift.append((o, {'action': 'REPAIR', 'target_id': 'entity.relay-good'}, _obs('room.shift', 3), {'ok': False}))
        train_shift.append((o, {'action': 'CONTRACT_FULFILL', 'target_id': 'contract.ab.1'}, _obs('room.shift', 3, contract_open=False), {'ok': True}))
    eval_shift = []
    for _ in range(6):
        o = _obs('room.shift', 4)
        eval_shift.append({
            'obs': o,
            'candidates': [
                {'key': 'shifted_repair', 'action': 'REPAIR', 'target_id': 'entity.relay-good'},
                {'key': 'shifted_contract', 'action': 'CONTRACT_FULFILL', 'target_id': 'contract.ab.1'},
            ],
            'outcomes': {
                'shifted_repair': {'ok': True, 'after': _obs('room.shift', 3, cond_good=80)},
                'shifted_contract': {'ok': False, 'after': _obs('room.shift', 3, contract_open=True)},
            },
        })

    scenarios = [
        _run_ablation_scenario(
            name='positive_noisy_affordance_ranking',
            expected_polarity='POSITIVE',
            train_history=train_pos,
            eval_turns=eval_pos,
            min_support=min_support,
        ),
        _run_ablation_scenario(
            name='neutral_cold_start_abstention',
            expected_polarity='NEUTRAL',
            train_history=train_cold,
            eval_turns=eval_cold,
            min_support=min_support,
        ),
        _run_ablation_scenario(
            name='negative_regime_shift_stale_prior',
            expected_polarity='NEGATIVE',
            train_history=train_shift,
            eval_turns=eval_shift,
            min_support=min_support,
        ),
    ]
    return {
        'schema_version': 1,
        'evidence_scope': 'SYNTHETIC_DETERMINISTIC_CONTROLLER_LOCAL',
        'canonical_engine_authority': 'HOSTED_REDUCERS_ONLY',
        'live_effectiveness': NOT_COMPUTABLE,
        'min_support': int(min_support),
        'scenarios': scenarios,
        'summary': {
            'label': 'OBSERVED',
            'scenarios_total': len(scenarios),
            'positive_scenarios': sum(s['observed_polarity'] == 'POSITIVE' for s in scenarios),
            'neutral_scenarios': sum(s['observed_polarity'] == 'NEUTRAL' for s in scenarios),
            'negative_scenarios': sum(s['observed_polarity'] == 'NEGATIVE' for s in scenarios),
        },
    }
