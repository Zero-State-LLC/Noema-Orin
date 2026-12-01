"""Pure offline gate composition; no dispatch, reservations, or production thresholds."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from noema_orin.pressure_probe_fixture import reduce_stalls
from noema_orin.rollout_evidence import FixtureWindow
from noema_orin.terminal_reservation import FixtureReservation


_TERMINAL = frozenset(('COMPLETED', 'CANCELLED_EXECUTION_ENDED', 'NEVER_STARTED'))


def _no_outstanding_hold(store_path):
    """True only if the #333 store holds no RESERVED or RUNNING row at all (read-only).

    A terminal proof for the expected key is not enough on its own: a stale
    terminal key must not satisfy the gate while another exact hold is still
    outstanding (ADVERSARY #344 B1). Any read error fails closed.
    """
    try:
        uri = Path(store_path).absolute().as_uri() + '?mode=ro'
        with closing(sqlite3.connect(uri, uri=True, timeout=0.2)) as db:
            if db.execute('PRAGMA user_version').fetchone() != (1,):
                return False
            held = db.execute("SELECT COUNT(*) FROM work WHERE state IN ('RESERVED', 'RUNNING')").fetchone()
            return held == (0,)
    except (sqlite3.Error, OSError, ValueError, TypeError):
        return False


def selection_enabled(charter_path):
    """True only if the supplied charter file parses and has `enabled` exactly True."""
    try:
        charter = json.loads(Path(charter_path).read_text())
    except (OSError, ValueError, TypeError):
        return False
    return type(charter) is dict and charter.get('enabled') is True


def evaluate(*, store_path, expected, first, last, boot, now_us, max_age_us, max_interval_us,
             some_limit, full_limit, stopped):
    """Evaluate two necessary conditions, not capacity, provenance, or permission to dispatch."""
    if stopped is not False:
        return 'BLOCKED_STOP'
    if not all(type(limit) in (float, int) for limit in (some_limit, full_limit)) or not (
            0 <= full_limit <= some_limit <= 100):
        return 'BLOCKED_POLICY'
    stalls = reduce_stalls(first, last, boot=boot, now_us=now_us, max_age_us=max_age_us,
                           max_interval_us=max_interval_us)
    if (stalls.status != 'OBSERVED' or not 0 <= stalls.full_pct <= full_limit
            or not 0 <= stalls.some_pct <= some_limit):
        return 'BLOCKED_PRESSURE'
    if (not isinstance(store_path, Path) or FixtureReservation(store_path).status(expected) not in _TERMINAL
            or not _no_outstanding_hold(store_path)):
        return 'BLOCKED_TERMINAL'
    return 'ELIGIBLE_OFFLINE_ONLY'


def eligible_turn(window, *, now, stopped, charter_path=None, **evidence):
    """Advance the supplied rehearsal window only; never rebuild it from evidence.

    With `charter_path`, a turn also requires that charter to be enabled, so a
    rollback to a disabled charter denies turns even without a stop (#344 N1).
    """
    if type(window) is not FixtureWindow or not window.permit(now=now, stopped=stopped):
        return False
    if charter_path is not None and not selection_enabled(charter_path):
        return False
    return (evaluate(stopped=stopped, **evidence) == 'ELIGIBLE_OFFLINE_ONLY'
            and window.begin_turn(now=now, stopped=stopped))
