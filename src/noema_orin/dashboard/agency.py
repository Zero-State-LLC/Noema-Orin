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

_STATUSES = frozenset(('pending', 'active', 'done', 'blocked'))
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


def agency_summary(mind: Path, *, role: str, live_binding: dict | None = None) -> dict:
    """Only caller-validated live bindings may authorize the active label.

    DashboardStateReader deliberately supplies none: its cached map/cohort are not
    independent proof of current world/genesis identity.
    """
    agenda = _read(mind / 'agenda.json')
    journal = _read(mind / 'outcome-journal.json')
    if journal is not None and not (type(journal.get('v')) is int and journal.get('v') == 1
                                    and type(journal.get('pending')) is list
                                    and type(journal.get('abandoned')) is list
                                    and all(type(row) is dict and row.get('status') in ('unknown', 'accepted', 'rejected') for row in journal['pending'])
                                    and all(type(row) is dict for row in journal['abandoned'])
                                    and type(journal.get('counters')) is dict):
        journal = None
    goals = []
    for row in _rows((agenda or {}).get('steps'), 5):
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
    pending = sum(g['status'] in ('pending', 'active') for g in goals)
    blocked = sum(g['status'] == 'blocked' for g in goals)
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
            'agenda_state': 'unknown' if agenda is None or any(g['status'] == 'unknown' for g in goals) else 'active' if pending else 'blocked' if blocked else 'idle',
            'settlement': 'unknown' if journal is None or unknown else 'idle',
            'pending_unknown_count': pending_unknown,
            'retained_unknown_count': retained_unknown,
            'outcomes': {key: _count(counters.get(key)) for key in _COUNTERS},
            'last_verified_sequence': max((g['verified_sequence'] for g in goals if g['verified_sequence'] is not None), default=None),
            'useful_outcomes': {'status': 'NOT_COMPUTABLE', 'count': None},
            'charter': charter}
