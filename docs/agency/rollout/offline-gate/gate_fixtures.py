"""Shared synthetic fixtures for the offline-gate rehearsal (not a test module).

Kept out of test_*.py so unittest discovery order cannot matter, and so the
native harnesses can import them without importing a test case.
"""
from pathlib import Path
import tempfile

from noema_orin.pressure_probe_fixture import Snapshot
from noema_orin.terminal_reservation import WorkKey


def snapshot(boot, at, some, full):
    return Snapshot(boot, at, f'some avg10=0.00 avg60=0.00 avg300=0.00 total={some}\n'
                              f'full avg10=0.00 avg60=0.00 avg300=0.00 total={full}\n')


BEFORE = snapshot('synthetic-boot', 1000, 20, 10)
HEALTHY = snapshot('synthetic-boot', 2000, 50, 20)  # 3% some, 1% full
HOT_SOME = snapshot('synthetic-boot', 2000, 190, 20)
HOT_FULL = snapshot('synthetic-boot', 2000, 65, 35)
OTHER_BOOT = snapshot('other-boot', 2000, 50, 20)
KEY = WorkKey('scope', 'cpu', 'generation', 'first')

# Synthetic evidence that passes the pressure half of the gate.
HEALTHY_EVIDENCE = dict(first=BEFORE, last=HEALTHY, boot='synthetic-boot', now_us=2010, max_age_us=100,
                        max_interval_us=2000, some_limit=5, full_limit=2)


def temp_root(case):
    """A per-test temporary directory (Python 3.10 compatible; no enterContext)."""
    directory = tempfile.TemporaryDirectory()
    case.addCleanup(directory.cleanup)
    return Path(directory.name)
