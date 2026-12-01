"""Pure offline gate composition; no dispatch, reservations, or production thresholds."""
from pathlib import Path

from noema_orin.pressure_probe_fixture import reduce_stalls
from noema_orin.rollout_evidence import FixtureWindow
from noema_orin.terminal_reservation import FixtureReservation


_TERMINAL = frozenset(('COMPLETED', 'CANCELLED_EXECUTION_ENDED', 'NEVER_STARTED'))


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
    if not isinstance(store_path, Path) or FixtureReservation(store_path).status(expected) not in _TERMINAL:
        return 'BLOCKED_TERMINAL'
    return 'ELIGIBLE_OFFLINE_ONLY'


def eligible_turn(window, *, now, stopped, **evidence):
    """Advance the supplied rehearsal window only; never rebuild it from evidence."""
    if type(window) is not FixtureWindow or not window.permit(now=now, stopped=stopped):
        return False
    return (evaluate(stopped=stopped, **evidence) == 'ELIGIBLE_OFFLINE_ONLY'
            and window.begin_turn(now=now, stopped=stopped))
