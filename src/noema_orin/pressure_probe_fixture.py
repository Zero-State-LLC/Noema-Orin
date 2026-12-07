"""Offline PSI interval and watchdog seam; no live sampler or admission wiring."""
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
import selectors
import subprocess
import sys
import time

_LIMIT = 4096
_PCT = r'(?:[0-9]{1,2}\.[0-9]{2}|100\.00)'
_LINE = re.compile(rf'(some|full) avg10=({_PCT}) avg60=({_PCT}) avg300=({_PCT}) total=([0-9]{{1,20}})')


@dataclass(frozen=True)
class Snapshot:
    boot: str
    at_us: int
    memory_psi: str


@dataclass(frozen=True)
class StallEvidence:
    status: str
    reason: str
    some_pct: float | None = None
    full_pct: float | None = None


def _unknown(reason):
    return StallEvidence('UNKNOWN', reason)


def parse_psi_lines(text: str, *, require_full: bool = True) -> dict[str, dict[str, float | int]] | None:
    """Parse bounded `/proc/pressure/{cpu,memory,io}` text; return None on any anomaly."""
    if type(text) is not str or not text or len(text) > 512:
        return None
    if any(ch != '\n' and not (' ' <= ch <= '~') for ch in text):
        return None
    rows: dict[str, dict[str, float | int]] = {}
    for line in text.splitlines():
        match = _LINE.fullmatch(line)
        if match is None:
            return None
        kind, avg10_raw, avg60_raw, avg300_raw, total_raw = match.groups()
        if kind in rows:
            return None
        total = int(total_raw)
        if not 0 <= total < 2**64:
            return None
        avgs = (float(avg10_raw), float(avg60_raw), float(avg300_raw))
        if not all(math.isfinite(v) and 0.0 <= v <= 100.0 for v in avgs):
            return None
        rows[kind] = {
            'avg10': avgs[0],
            'avg60': avgs[1],
            'avg300': avgs[2],
            'total': total,
        }
    if 'some' not in rows or (require_full and 'full' not in rows):
        return None
    if 'full' in rows and any(
        rows['full'][field] > rows['some'][field]
        for field in ('avg10', 'avg60', 'avg300', 'total')
    ):
        return None
    return rows


def _totals(text):
    rows = parse_psi_lines(text, require_full=True)
    if rows is None:
        return None
    return rows['some']['total'], rows['full']['total']


def reduce_stalls(first, last, *, boot, now_us, max_age_us, max_interval_us):
    """Reduce trusted same-boot totals; the caller establishes provenance."""
    if (type(first) is not Snapshot or type(last) is not Snapshot or type(boot) is not str
            or not 0 < len(boot) <= 128 or type(first.boot) is not str or type(last.boot) is not str
            or first.boot != boot or last.boot != boot):
        return _unknown('boot_unverified')
    if not all(type(value) is int and 0 <= value < 2**64 for value in
               (first.at_us, last.at_us, now_us, max_age_us, max_interval_us)):
        return _unknown('invalid_time')
    interval = last.at_us - first.at_us
    if not (0 < interval <= max_interval_us and 0 <= now_us - last.at_us <= max_age_us and max_age_us):
        return _unknown('invalid_interval_or_freshness')
    before, after = _totals(first.memory_psi), _totals(last.memory_psi)
    if before is None or after is None:
        return _unknown('invalid_stall_totals')
    some, full = (after[i] - before[i] for i in (0, 1))
    if not 0 <= full <= some <= interval:
        return _unknown('invalid_stall_delta')
    return StallEvidence('OBSERVED', 'same_boot_interval', 100*some/interval, 100*full/interval)


def _strict_object(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError('duplicate field')
    return result


def read_fixture_pressure(program: Path, *, timeout, boot, now_us, max_age_us, max_interval_us):
    """Run an explicitly supplied, trusted, one-process fixture (no child processes).

    External wall watchdog and bounded stdout; never executes a shell. This is
    not a sandbox and cannot bound uninterruptible kernel I/O or process spawn.
    """
    if type(timeout) not in (float, int) or not 0 < timeout <= 2 or not math.isfinite(timeout):
        return _unknown('invalid_deadline')
    deadline = time.monotonic() + timeout
    try:
        with subprocess.Popen([sys.executable, '-I', '-B', str(Path(program).resolve())],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, env={}) as worker:
            try:
                frame = bytearray()
                with selectors.DefaultSelector() as selector:
                    selector.register(worker.stdout, selectors.EVENT_READ)
                    while True:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0 or not selector.select(remaining):
                            return _unknown('read_deadline')
                        chunk = os.read(worker.stdout.fileno(), _LIMIT + 1 - len(frame))
                        if not chunk:
                            break
                        frame.extend(chunk)
                        if len(frame) > _LIMIT:
                            return _unknown('frame_too_large')
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return _unknown('read_deadline')
                if worker.wait(timeout=remaining) != 0:
                    return _unknown('probe_failed')
                if time.monotonic() >= deadline:
                    return _unknown('read_deadline')
            finally:
                if worker.poll() is None:
                    worker.kill()  # Popen context reaps even on the denial paths.
    except subprocess.TimeoutExpired:
        return _unknown('read_deadline')
    except (OSError, ValueError, TypeError):
        return _unknown('probe_failed')
    try:
        data = json.loads(frame, object_pairs_hook=_strict_object)
        if type(data) is not list or len(data) != 2:
            return _unknown('invalid_frame')
        first, last = (Snapshot(**row) for row in data)
    except (ValueError, TypeError, RecursionError):
        return _unknown('invalid_frame')
    try:
        sample_end = now_us()
    except Exception:
        return _unknown('clock_unavailable')
    return reduce_stalls(first, last, boot=boot, now_us=sample_end,
                         max_age_us=max_age_us, max_interval_us=max_interval_us)
