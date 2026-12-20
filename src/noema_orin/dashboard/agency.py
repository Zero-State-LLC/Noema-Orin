"""Fail-closed public projection of private controller agency files.

This is telemetry, never canonical world evidence or activation authority.
"""
from __future__ import annotations

import json
import os
import stat
from pathlib import Path

from ..agenda import GOAL_COMPLETION_VERBS
from ..charters import load_active_charter
from ..outcome_memory import MAX_PROCESSED, USEFUL_OUTCOME_KINDS, compute_useful_outcomes

_STATUSES = frozenset(('pending', 'active', 'done', 'blocked', 'suspended', 'resumable'))
_COUNTERS = ('accepted', 'rejected', 'abandoned_unknown', 'evicted_unknown', 'corrupt')


def _read(path: Path, limit: int = 700_000) -> dict | None:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
                return None
            raw = stream.read(limit + 1)
        if len(raw) > limit:
            return None
        value = json.loads(raw)
        return value if type(value) is dict else None
    except (OSError, ValueError, RecursionError, UnicodeError):
        return None


def _count(value: object) -> int:
    return min(value, 2**53 - 1) if type(value) is int and value >= 0 else 0


def _rows(value: object, limit: int) -> list[dict]:
    return [row for row in value[:limit] if type(row) is dict] if type(value) is list else []


_BLOCKED_REASONS = ('dependency_pending', 'dependency_missing', 'dependency_cycle',
                    'dependency_failed', 'resource_unknown', 'resource_shortage',
                    'invalid_plan', 'expired', 'claimed_by_peer', 'manual', 'other')
_RELATIONSHIP_CATEGORIES = ('cooperation', 'reliability', 'reciprocity', 'conflict', 'unknown')


def _mapping(value: object) -> dict:
    return value if type(value) is dict else {}


def _bounded(value: object) -> int:
    return min(_count(value), 1024)


def _enum(value: object, allowed: tuple[str, ...], default: str = 'NOT_COMPUTABLE') -> str:
    return value if type(value) is str and value in allowed else default


def project_phase2(raw: object) -> dict:
    """Pure aggregate pulse allowlist. No paths, identity or activation authority.

    The producer owns current-scope selection and evidence reconciliation. The
    dashboard only sanitizes its redacted pulse, never discovers scoped stores.
    """
    raw = _mapping(raw)
    planning = _mapping(raw.get('planning'))
    relationships = _mapping(raw.get('relationships'))
    categories = _mapping(relationships.get('categories'))
    admission = _mapping(raw.get('admission'))
    evaluation = _mapping(raw.get('evaluation'))
    status = _enum(planning.get('status'), ('available', 'NOT_COMPUTABLE'))
    available = status == 'available'
    milestone_count = min(_bounded(planning.get('milestone_count')), 40) if available else 0
    reasons = _mapping(planning.get('blocked_reasons')) if available else {}
    return {
        'label': 'TELEMETRY',
        'planning': {'status': status,
                     'dependency_count': min(_bounded(planning.get('dependency_count')), 20) if available else 0,
                     'project_count': min(_bounded(planning.get('project_count')), 5) if available else 0,
                     'milestone_count': milestone_count,
                     'milestone_verified_count': min(_bounded(planning.get('milestone_verified_count')), milestone_count),
                     'blocked_reasons': {key: min(_bounded(reasons.get(key)), 5) for key in _BLOCKED_REASONS}},
        'relationships': {'status': _enum(relationships.get('status'), ('OBSERVED', 'INFERRED', 'NOT_COMPUTABLE')),
                          'categories': {key: _bounded(categories.get(key)) for key in _RELATIONSHIP_CATEGORIES}},
        'admission': {'status': _enum(admission.get('status'), ('idle', 'admitted', 'queued', 'saturated', 'stopped', 'unavailable')),
                      'waiting_count': _bounded(admission.get('waiting_count')),
                      'active_count': _bounded(admission.get('active_count'))},
        'evaluation': {'stage': 'Stage1', 'status': _enum(evaluation.get('status'), ('evaluated', 'insufficient_data', 'incompatible', 'NOT_COMPUTABLE')),
                       'sample_count': _bounded(evaluation.get('sample_count')),
                       'label': 'INFERRED', 'action_selection': 'unchanged'},
    }


def summarize_phase2_agenda(agenda: dict | None) -> dict:
    """Producer helper for an explicitly selected current-scope agenda only.

    Never called by the dashboard reader. The runtime producer must establish
    authenticated scope before supplying this value and publishing its pulse.

    Five runnable slots, four dependencies per slot and eight milestones per slot
    bound both inspection and output. Counts describe retained local telemetry only.
    """
    rows = _rows((agenda or {}).get('steps'), 5)
    reasons = dict.fromkeys(_BLOCKED_REASONS, 0)
    projects = set()
    dependencies = milestones = verified = 0
    for row in rows:
        deps = row.get('depends_on')
        if type(deps) is list:
            dependencies += sum(type(v) is str and 0 < len(v) <= 160 for v in deps[:4])
        project = _mapping(row.get('project')).get('project_id')
        if type(project) is str and 0 < len(project) <= 128:
            projects.add(project)
        reason = row.get('blocked_reason')
        if row.get('status') in ('blocked', 'suspended'):
            category = 'manual' if type(reason) is str and reason.startswith('manual:') else _enum(reason, _BLOCKED_REASONS, 'other')
            reasons[category] += 1
        evidence = _mapping(row.get('evidence'))
        sequence = evidence.get('sequence')
        observed = evidence.get('label') == 'OBSERVED' and type(sequence) is int and sequence >= 0
        for value in list(_mapping(row.get('milestones')).values())[:8]:
            if type(value) is str and value in ('pending', 'observed', 'blocked'):
                milestones += 1
                verified += int(value == 'observed' and observed)
    meta = _mapping((agenda or {}).get('metadata'))
    relationships = _mapping(meta.get('relationships'))
    categories = _mapping(relationships.get('categories'))
    admission = _mapping(meta.get('admission'))
    evaluation = _mapping(meta.get('stage1_evaluation'))
    return {
        'label': 'TELEMETRY',
        'planning': {'status': 'available' if agenda is not None and type(agenda.get('steps')) is list else 'NOT_COMPUTABLE',
                     'dependency_count': dependencies, 'project_count': len(projects),
                     'milestone_count': milestones, 'milestone_verified_count': verified,
                     'blocked_reasons': reasons},
        'relationships': {'status': _enum(relationships.get('status'), ('OBSERVED', 'INFERRED', 'NOT_COMPUTABLE')),
                          'categories': {key: _bounded(categories.get(key)) for key in _RELATIONSHIP_CATEGORIES}},
        'admission': {'status': _enum(admission.get('status'), ('idle', 'admitted', 'queued', 'saturated', 'stopped', 'unavailable')),
                      'waiting_count': _bounded(admission.get('waiting_count')),
                      'active_count': _bounded(admission.get('active_count'))},
        'evaluation': {'stage': 'Stage1', 'status': _enum(evaluation.get('status'), ('evaluated', 'insufficient_data', 'incompatible', 'NOT_COMPUTABLE')),
                       'sample_count': _bounded(evaluation.get('sample_count')),
                       'label': 'INFERRED', 'action_selection': 'unchanged'},
    }


def agency_summary(mind: Path, *, role: str, live_binding: dict | None = None) -> dict:
    """Only caller-validated live bindings may authorize the active label.

    DashboardStateReader deliberately supplies none: its cached map/cohort are not
    independent proof of current world/genesis identity.
    """
    agenda = _read(mind / 'agenda.json')
    journal = _read(mind / 'outcome-journal.json')
    if journal is not None:
        receipts = journal.get('canonical_receipts')
        receipts_ok = 'canonical_receipts' not in journal or (
            type(receipts) is list
            and len(receipts) <= MAX_PROCESSED
            and all(
                type(row) is dict
                and type(row.get('id')) is str and len(row['id']) == 64
                and type(row.get('useful')) is bool
                and (row.get('kind') is None or (type(row.get('kind')) is str and row['kind'] in USEFUL_OUTCOME_KINDS))
                and (not row.get('useful') or row.get('kind') is not None)
                for row in receipts
            )
        )
        if not (type(journal.get('v')) is int and journal.get('v') == 1
                and type(journal.get('pending')) is list
                and type(journal.get('abandoned')) is list
                and all(type(row) is dict and row.get('status') in ('unknown', 'accepted', 'rejected') for row in journal['pending'])
                and all(type(row) is dict for row in journal['abandoned'])
                and type(journal.get('counters')) is dict
                and receipts_ok):
            journal = None
    step_rows = (agenda or {}).get('steps')
    goals = []
    for row in _rows(step_rows, 5):
        kind = row.get('goal_kind')
        status = row.get('status')
        evidence = row.get('evidence')
        observed = type(evidence) is dict and evidence.get('label') == 'OBSERVED'
        sequence = evidence.get('sequence') if observed else None
        verified = _count(sequence) if type(sequence) is int and sequence >= 0 else None
        goals.append({'goal_kind': kind if type(kind) is str and kind in GOAL_COMPLETION_VERBS else 'unknown',
                      'status': status if type(status) is str and status in _STATUSES else 'unknown',
                      'evidence_count': int(observed),
                      'verified_sequence': verified})
    agenda_readable = type(step_rows) is list and len(goals) == min(len(step_rows), 5)
    agenda_available = agenda_readable and all(g['status'] != 'unknown' and g['goal_kind'] != 'unknown' for g in goals)
    pending = sum(g['status'] in ('pending', 'active') for g in goals) if agenda_readable else None
    blocked = sum(g['status'] == 'blocked' for g in goals) if agenda_readable else None
    pending_rows = _rows((journal or {}).get('pending'), 64)
    pending_unknown = sum(row.get('status') not in ('accepted', 'rejected') for row in pending_rows)
    retained_unknown = len(_rows((journal or {}).get('abandoned'), 64))
    unknown = pending_unknown + retained_unknown
    counters = (journal or {}).get('counters')
    counters = counters if type(counters) is dict else {}
    # Accepted receipts are not useful-outcome measurements.
    charter = {'status': 'not_configured'}
    config = _read(mind / 'charter.json', 4096)
    if config is not None:
        charter['status'] = 'configured_not_active'
    elif (mind / 'charter.json').exists():
        charter['status'] = 'invalid'
    if type(live_binding) is dict:
        try:
            active = load_active_charter(mind, role, **live_binding)
        except (TypeError, ValueError):
            active = None
        if active is not None:
            charter = {'status': 'active', 'presentation': active.presentation,
                       'objective_categories': [o.key for o in active.objectives]}
    return {'label': 'TELEMETRY', 'epoch': _count((agenda or {}).get('epoch')), 'goals': goals, 'pending_count': pending,
            'blocked_count': blocked,
            'agenda_state': 'unknown' if not agenda_available else 'active' if pending else 'blocked' if blocked else 'idle',
            'settlement': 'unknown' if journal is None or unknown else 'idle',
            'pending_unknown_count': pending_unknown if journal is not None else None,
            'retained_unknown_count': retained_unknown if journal is not None else None,
            'outcomes': {key: _count(counters.get(key)) for key in _COUNTERS},
            'last_verified_sequence': max((g['verified_sequence'] for g in goals if g['verified_sequence'] is not None), default=None),
            'useful_outcomes': compute_useful_outcomes(journal),
            'phase2': project_phase2(_read(mind / 'agency-status.json', 16_384)),
            'charter': charter}
