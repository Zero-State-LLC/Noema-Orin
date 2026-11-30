import json
from pathlib import Path
import tempfile
import time
import unittest
from dataclasses import replace

from noema_orin.pressure_probe_fixture import Snapshot, read_fixture_pressure, reduce_stalls


def psi(some, full):
    return f'some avg10=0.00 avg60=0.00 avg300=0.00 total={some}\nfull avg10=0.00 avg60=0.00 avg300=0.00 total={full}\n'


FIRST = Snapshot('boot-a', 9_000_000, psi(200_000, 100_000))
LAST = Snapshot('boot-a', 10_000_000, psi(450_000, 150_000))


class PressureProbeFixtureTests(unittest.TestCase):
    def reduce(self, first=FIRST, last=LAST):
        return reduce_stalls(first, last, boot='boot-a', now_us=11_000_000,
                             max_age_us=1_000_000, max_interval_us=2_000_000)

    def test_uses_cumulative_microseconds_over_same_boot_interval(self):
        report = self.reduce()
        self.assertEqual((report.status, report.some_pct, report.full_pct), ('OBSERVED', 25, 5))
        for invalid in (replace(LAST, boot='boot-b'), replace(LAST, at_us=FIRST.at_us),
                        replace(LAST, at_us=9_900_000), replace(LAST, at_us=12_000_000),
                        replace(LAST, memory_psi=None), replace(LAST, memory_psi=psi(100, 50)),
                        replace(LAST, memory_psi=psi(250_000, 200_000)),
                        replace(LAST, memory_psi=psi(1_300_000, 200_000)),
                        replace(LAST, memory_psi=LAST.memory_psi*2)):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.reduce(last=invalid).status, 'UNKNOWN')
        self.assertEqual(self.reduce(first=replace(FIRST, at_us=1)).status, 'UNKNOWN')

    def run_fixture(self, source, timeout):
        with tempfile.TemporaryDirectory() as root:
            program = Path(root) / 'fixture.py'
            program.write_text(source)
            return read_fixture_pressure(program, timeout=timeout, boot='boot-a',
                                         now_us=lambda: 11_000_000, max_age_us=1_000_000,
                                         max_interval_us=2_000_000)

    def test_watchdog_reaps_wedged_probe_and_denies(self):
        start = time.monotonic()
        report = self.run_fixture('import time; time.sleep(8)', timeout=0.15)
        self.assertEqual((report.status, report.reason), ('UNKNOWN', 'read_deadline'))
        self.assertLess(time.monotonic() - start, 3)

    def test_watchdog_reads_small_frame_and_denies_oversized_output(self):
        frame = [{"boot": s.boot, "at_us": s.at_us, "memory_psi": s.memory_psi} for s in (FIRST, LAST)]
        self.assertEqual(self.run_fixture(f'print({json.dumps(frame)!r})', timeout=1.5).some_pct, 25)
        report = self.run_fixture("print('x'*65536)", timeout=1.5)
        self.assertEqual((report.status, report.reason), ('UNKNOWN', 'frame_too_large'))
        report = self.run_fixture("print('not JSON')", timeout=1.5)
        self.assertEqual((report.status, report.reason), ('UNKNOWN', 'invalid_frame'))
