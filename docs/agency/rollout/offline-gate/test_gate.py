"""Pressure and exact terminal evidence meet only in the off-board rehearsal."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from noema_orin.pressure_probe_fixture import Snapshot
from noema_orin.terminal_reservation import FixtureReservation, WorkKey
from rehearsal_gate import evaluate


def snapshot(boot, at, some, full):
    return Snapshot(boot, at, f'some avg10=0.00 avg60=0.00 avg300=0.00 total={some}\n'
                              f'full avg10=0.00 avg60=0.00 avg300=0.00 total={full}\n')


BEFORE = snapshot('synthetic-boot', 1000, 20, 10)
HEALTHY = snapshot('synthetic-boot', 2000, 50, 20)  # 3% some, 1% full
HOT_SOME = snapshot('synthetic-boot', 2000, 190, 20)
HOT_FULL = snapshot('synthetic-boot', 2000, 65, 35)
OTHER_BOOT = snapshot('other-boot', 2000, 50, 20)
KEY = WorkKey('scope', 'cpu', 'generation', 'first')


class GateTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / 'hold.db'
        self.store = FixtureReservation.initialize(self.path)
        self.assertTrue(self.store.reserve(KEY))
        self.assertTrue(self.store.claim(KEY))

    def result(self, last=HEALTHY, key=KEY, **updates):
        args = dict(store_path=self.path, expected=key, first=BEFORE, last=last, boot='synthetic-boot',
                    now_us=2010, max_age_us=100, max_interval_us=2000, some_limit=5, full_limit=2,
                    stopped=False)
        return evaluate(**(args | updates))

    def test_truth_table(self):
        self.assertEqual(self.result(), 'BLOCKED_TERMINAL')
        self.assertEqual(self.result(OTHER_BOOT), 'BLOCKED_PRESSURE')
        self.assertTrue(self.store.record_terminal(KEY, 'COMPLETED'))
        self.assertEqual(self.result(OTHER_BOOT), 'BLOCKED_PRESSURE')
        self.assertEqual(self.result(), 'ELIGIBLE_OFFLINE_ONLY')
        self.assertEqual(self.store.status(KEY), 'COMPLETED')

    def test_pressure_fail_closed(self):
        self.assertTrue(self.store.record_terminal(KEY, 'COMPLETED'))
        for last in (HOT_SOME, HOT_FULL, OTHER_BOOT, None, Snapshot('synthetic-boot', 2000, '')):
            with self.subTest(last=last):
                self.assertEqual(self.result(last), 'BLOCKED_PRESSURE')
        self.assertEqual(self.result(now_us=2140), 'BLOCKED_PRESSURE')
        self.assertEqual(self.result(some_limit=float('nan')), 'BLOCKED_POLICY')
        self.assertEqual(self.result(full_limit=True), 'BLOCKED_POLICY')

    def test_wrong_exact_key_and_missing_store(self):
        self.assertTrue(self.store.record_terminal(KEY, 'COMPLETED'))
        for key in (WorkKey('other', 'cpu', 'generation', 'first'),
                    WorkKey('scope', 'other', 'generation', 'first'),
                    WorkKey('scope', 'cpu', 'next', 'first'),
                    WorkKey('scope', 'cpu', 'generation', 'another')):
            with self.subTest(key=key):
                self.assertEqual(self.result(key=key), 'BLOCKED_TERMINAL')
        absent = self.root / 'missing.db'
        self.assertEqual(self.result(store_path=absent), 'BLOCKED_TERMINAL')
        self.assertFalse(absent.exists())

    def test_human_stop_precedes_evidence_and_never_clears_hold(self):
        with patch.object(FixtureReservation, 'status', side_effect=AssertionError('read during stop')):
            self.assertEqual(self.result(stopped=True), 'BLOCKED_STOP')
            self.assertEqual(self.result(stopped=None), 'BLOCKED_STOP')
        self.assertEqual(self.store.status(KEY), 'RUNNING')
        # An explicit unstop does not bypass the outstanding hold.
        self.assertEqual(self.result(stopped=False), 'BLOCKED_TERMINAL')

    def test_exact_other_terminal_proofs_and_reserved_hold(self):
        self.assertTrue(self.store.record_terminal(KEY, 'CANCELLED_EXECUTION_ENDED'))
        self.assertEqual(self.result(), 'ELIGIBLE_OFFLINE_ONLY')
        pending = WorkKey('scope', 'cpu', 'generation', 'second')
        self.assertTrue(self.store.reserve(pending))
        self.assertEqual(self.result(key=pending), 'BLOCKED_TERMINAL')
        self.assertTrue(self.store.record_terminal(pending, 'NEVER_STARTED'))
        self.assertEqual(self.result(key=pending), 'ELIGIBLE_OFFLINE_ONLY')


if __name__ == '__main__':
    unittest.main()
