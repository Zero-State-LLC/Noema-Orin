"""Fixture-only rollout decisions. Not wired into live admission or the CLI.

Provider adapters must separately establish provenance and enforce the probe read
budget. These pure decisions cannot authenticate a mapping or interrupt a read.
"""
from dataclasses import dataclass
from math import isfinite


def _number(value):
    try:
        return type(value) in (int, float) and isfinite(value)
    except OverflowError:
        return False


@dataclass(frozen=True)
class PressureSample:
    boot: str
    start: float
    end: float
    gpu_pct: float
    available_mib: float
    swap_in_pps: float
    swap_out_pps: float
    stall_pct: float


def pressure_is_current(sample, *, boot, now, max_age):
    """Validate a sample from a trusted provider, not the operational thresholds."""
    if (type(sample) is not PressureSample or not isinstance(boot, str) or not boot
            or sample.boot != boot or not all(map(_number, (sample.start, sample.end,
                sample.gpu_pct, sample.available_mib, sample.swap_in_pps,
                sample.swap_out_pps, sample.stall_pct, now, max_age)))):
        return False
    return (max_age > 0 and 0 <= sample.start < sample.end <= now
            and now - sample.end <= max_age and 0 <= sample.gpu_pct <= 100
            and 0 <= sample.stall_pct <= 100
            and min(sample.available_mib, sample.swap_in_pps, sample.swap_out_pps) >= 0)


@dataclass(frozen=True)
class RequestEvidence:
    backend: str
    request_id: str
    disposition: str


def _identifier(value):
    return type(value) is str and 0 < len(value) <= 128


class BackendEvidence:
    """Single fixture owner's request lifecycle, including fallback attempts.

    No persistence, cross-process coordination or provider authentication. A real
    adapter must supply trusted terminal evidence and retain unresolved work across
    supervisor loss before it can use these semantics in live admission.
    """
    def __init__(self):
        self._pending = None
        self._seen = set()

    def begin(self, backend, request_id):
        if (self._pending is not None or len(self._seen) >= 300
                or not _identifier(backend) or not _identifier(request_id)
                or request_id in self._seen):
            return False
        self._seen.add(request_id)
        self._pending = (backend, request_id)
        return True

    def record(self, proof):
        if (type(proof) is not RequestEvidence or self._pending != (proof.backend, proof.request_id)
                or proof.disposition not in ('completed', 'cancelled_execution_ended', 'never_started')):
            return False
        self._pending = None
        return True


class FixtureWindow:
    """A monotonic rehearsal budget. Check stop/time again before each effect."""
    def __init__(self, *, start, duration, max_turns):
        if (not _number(start) or start < 0 or not _number(duration) or not 0 < duration <= 3600
                or type(max_turns) is not int or not 1 <= max_turns <= 100):
            raise ValueError('invalid fixture limits')
        self._deadline = start + duration
        self._observed = start
        self._cap = max_turns
        self._turns = 0
        self._closed = False

    def permit_effect(self, *, now, stopped):
        """Recheck stop/time before an effect in an already-started turn."""
        return self._check(now, stopped) and self._turns > 0

    def permit(self, *, now, stopped):
        if self._turns >= self._cap:
            self._closed = True
        return self._check(now, stopped)

    def _check(self, now, stopped):
        if (stopped is not False or not _number(now) or now < self._observed
                or now >= self._deadline):
            self._closed = True
        if self._closed:
            return False
        self._observed = now
        return True

    def begin_turn(self, *, now, stopped):
        if not self.permit(now=now, stopped=stopped):
            return False
        self._turns += 1
        return True
