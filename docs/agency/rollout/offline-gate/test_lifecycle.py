"""A late real fixture receipt does not reset a stopped or capped window."""
from pathlib import Path
import tempfile
import unittest

from noema_orin.rollout_evidence import FixtureWindow
from noema_orin.terminal_reservation import FixtureReservation, WorkKey
from rehearsal_gate import eligible_turn
from test_gate import BEFORE, HEALTHY, KEY


PREVIOUS = WorkKey('scope', 'cpu', 'generation', 'predecessor')
FALLBACK = WorkKey('scope', 'other', 'next', 'fallback')


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'holds.db'
        self.store = FixtureReservation.initialize(self.path)
        self.assertTrue(self.store.reserve(PREVIOUS))
        self.assertTrue(self.store.record_terminal(PREVIOUS, 'NEVER_STARTED'))

    def turn(self, window, now, *, stopped=False, expected=KEY):
        return eligible_turn(window, now=now, stopped=stopped, store_path=self.path, expected=expected,
                             first=BEFORE, last=HEALTHY, boot='synthetic-boot', now_us=2010,
                             max_age_us=100, max_interval_us=2000, some_limit=5, full_limit=2)

    def launch_first(self, window):
        self.assertTrue(self.turn(window, 1, expected=PREVIOUS))
        self.assertTrue(self.store.reserve(KEY))
        self.assertTrue(self.store.claim(KEY))

    def assert_settlement_does_not_restart(self, window, now):
        reopened = FixtureReservation(self.path)
        self.assertEqual(reopened.status(KEY), 'RUNNING')
        self.assertFalse(reopened.reserve(FALLBACK))
        self.assertFalse(self.turn(None, now))  # missing old window after a restart
        self.assertTrue(reopened.record_terminal(KEY, 'COMPLETED'))
        self.assertEqual(reopened.status(KEY), 'COMPLETED')
        self.assertFalse(self.turn(window, now))
        self.assertFalse(self.turn(None, now))
        self.assertEqual(reopened.status(FALLBACK), 'UNKNOWN')

    def test_human_stop_latches_during_existing_hold(self):
        window = FixtureWindow(start=0, duration=10, max_turns=3)
        self.launch_first(window)
        self.assertFalse(self.turn(window, 2, stopped=True))
        self.assertFalse(window.permit_effect(now=2, stopped=False))
        self.assert_settlement_does_not_restart(window, 3)

    def test_elapsed_cap_wins_at_deadline_with_turns_left(self):
        window = FixtureWindow(start=0, duration=2, max_turns=3)
        self.launch_first(window)
        self.assertFalse(window.permit_effect(now=2, stopped=False))
        self.assert_settlement_does_not_restart(window, 2)

    def test_turn_cap_wins_before_elapsed_cap(self):
        window = FixtureWindow(start=0, duration=10, max_turns=1)
        self.launch_first(window)
        self.assertFalse(self.turn(window, 2))
        self.assert_settlement_does_not_restart(window, 3)

    def test_missing_evidence_does_not_consume_turn(self):
        window = FixtureWindow(start=0, duration=10, max_turns=1)
        self.assertFalse(self.turn(window, 1))
        self.assertTrue(self.turn(window, 2, expected=PREVIOUS))
        self.assertFalse(self.turn(window, 3, expected=PREVIOUS))


if __name__ == '__main__':
    unittest.main()
