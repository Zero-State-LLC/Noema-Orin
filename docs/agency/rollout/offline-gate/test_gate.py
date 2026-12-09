"""Pressure and exact terminal evidence meet only in the off-board rehearsal."""
from unittest.mock import patch
import unittest

from noema_orin.pressure_probe_fixture import Snapshot
from noema_orin.rollout_evidence import FixtureWindow
from noema_orin.terminal_reservation import FixtureReservation, WorkKey
from gate_fixtures import BEFORE, HEALTHY, HEALTHY_EVIDENCE, HOT_FULL, HOT_SOME, KEY, OTHER_BOOT, temp_root
from rehearsal_gate import eligible_turn, evaluate


class GateTests(unittest.TestCase):
    def setUp(self):
        self.root = temp_root(self)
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


    def test_failed_is_an_exact_terminal_proof_on_a_schema_2_store(self):
        # D-141: FAILED means the local worker is confirmed gone and the hold released (D-124).
        self.assertTrue(self.store.record_terminal(KEY, 'FAILED'))
        self.assertEqual(self.result(), 'ELIGIBLE_OFFLINE_ONLY')

    def test_schema_1_store_still_evaluates_and_unknown_schema_blocks(self):
        import sqlite3
        from contextlib import closing
        from noema_orin import terminal_reservation
        legacy = self.root / 'legacy.db'
        with closing(sqlite3.connect(legacy)) as db:
            db.executescript(terminal_reservation._SCHEMA)
        store = FixtureReservation(legacy)
        self.assertTrue(store.reserve(KEY) and store.claim(KEY))
        self.assertEqual(self.result(store_path=legacy), 'BLOCKED_TERMINAL')
        self.assertTrue(store.record_terminal(KEY, 'COMPLETED'))
        self.assertEqual(self.result(store_path=legacy), 'ELIGIBLE_OFFLINE_ONLY')
        with closing(sqlite3.connect(legacy)) as db:
            db.execute('PRAGMA user_version = 3')
        self.assertEqual(self.result(store_path=legacy), 'BLOCKED_TERMINAL')

    def test_non_path_store_is_refused(self):
        self.assertTrue(self.store.record_terminal(KEY, 'COMPLETED'))
        self.assertEqual(self.result(), 'ELIGIBLE_OFFLINE_ONLY')
        self.assertEqual(self.result(store_path=str(self.path)), 'BLOCKED_TERMINAL')


class OutstandingHoldTests(unittest.TestCase):
    """ADVERSARY #344 B1: a stale terminal key cannot satisfy the gate while another hold is held."""

    def setUp(self):
        self.path = temp_root(self) / 'holds.db'
        self.store = FixtureReservation.initialize(self.path)
        self.prior = WorkKey('scope', 'cpu', 'generation', 'prior')
        self.current = WorkKey('scope', 'cpu', 'generation', 'current')
        self.assertTrue(self.store.reserve(self.prior))
        self.assertTrue(self.store.record_terminal(self.prior, 'NEVER_STARTED'))

    def result(self, expected):
        return evaluate(store_path=self.path, expected=expected, stopped=False, **HEALTHY_EVIDENCE)

    def test_prior_never_started_with_current_running_is_blocked_and_grants_no_turns(self):
        self.assertEqual(self.result(self.prior), 'ELIGIBLE_OFFLINE_ONLY')  # control: nothing held yet
        self.assertTrue(self.store.reserve(self.current))
        self.assertTrue(self.store.claim(self.current))
        self.assertEqual(self.store.status(self.current), 'RUNNING')
        self.assertEqual(self.store.status(self.prior), 'NEVER_STARTED')
        self.assertEqual(self.result(self.prior), 'BLOCKED_TERMINAL')
        self.assertEqual(self.result(self.current), 'BLOCKED_TERMINAL')
        window = FixtureWindow(start=0, duration=10, max_turns=3)
        for now in (1, 2, 3):
            self.assertFalse(eligible_turn(window, now=now, stopped=False, store_path=self.path,
                                           expected=self.prior, **HEALTHY_EVIDENCE))
        self.assertFalse(window.permit_effect(now=4, stopped=False))  # no turn was ever begun
        self.assertEqual(self.store.status(self.current), 'RUNNING')
        # Settling the outstanding hold makes the exact proof sufficient again.
        self.assertTrue(self.store.record_terminal(self.current, 'COMPLETED'))
        self.assertEqual(self.result(self.prior), 'ELIGIBLE_OFFLINE_ONLY')
        self.assertTrue(eligible_turn(window, now=5, stopped=False, store_path=self.path,
                                      expected=self.current, **HEALTHY_EVIDENCE))

    def test_prior_terminal_with_current_reserved_is_blocked(self):
        self.assertTrue(self.store.reserve(self.current))
        self.assertEqual(self.store.status(self.current), 'RESERVED')
        self.assertEqual(self.result(self.prior), 'BLOCKED_TERMINAL')

    def test_unreadable_store_fails_closed(self):
        self.assertEqual(self.result(self.prior), 'ELIGIBLE_OFFLINE_ONLY')
        self.path.write_bytes(b'not a database')
        self.assertEqual(self.result(self.prior), 'BLOCKED_TERMINAL')


if __name__ == '__main__':
    unittest.main()
