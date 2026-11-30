from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Barrier
import unittest
from dataclasses import replace

from noema_orin.terminal_reservation import FixtureReservation, WorkKey


A = WorkKey('scope-a', 'backend-a', 'generation-1', 'request-a')
B = WorkKey('scope-b', 'backend-a', 'generation-2', 'request-b')


class SyntheticScheduler:
    def __init__(self, store):
        self.store = store
        self.in_execution = set()

    def dispatch(self, key):
        if not self.store.claim(key):
            return False
        self.in_execution.add(key)
        return True

    def terminal(self, key, outcome):
        return key not in self.in_execution and self.store.record_terminal(key, outcome)


class TerminalReservationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'reservations.db'
        self.store = FixtureReservation.initialize(self.path)

    def reopen(self):
        return FixtureReservation(self.path)

    def test_controller_process_loss_does_not_release_active_work(self):
        child = """
import os, sys
from pathlib import Path
from noema_orin.terminal_reservation import FixtureReservation, WorkKey
s = FixtureReservation(Path(sys.argv[1]))
a = WorkKey('scope-a', 'backend-a', 'generation-1', 'request-a')
assert s.reserve(a) and s.claim(a)
os._exit(73)
"""
        env = {**os.environ, 'PYTHONPATH': str(Path(__file__).resolve().parents[1] / 'src')}
        result = subprocess.run([sys.executable, '-c', child, str(self.path)], env=env, timeout=8)
        self.assertEqual(result.returncode, 73)
        recovered = self.reopen()
        self.assertEqual(recovered.status(A), 'RUNNING')
        self.assertFalse(recovered.reserve(B))
        self.assertFalse(recovered.record_terminal(replace(A, generation='generation-2'), 'COMPLETED'))
        self.assertTrue(recovered.record_terminal(A, 'COMPLETED'))
        self.assertEqual(self.reopen().status(A), 'COMPLETED')
        self.assertTrue(self.reopen().reserve(B))
        self.assertTrue(self.reopen().record_terminal(A, 'COMPLETED'))
        self.assertEqual(self.reopen().status(B), 'RESERVED')

    def test_cancel_ack_and_held_work_do_not_clear_reservation(self):
        backend = SyntheticScheduler(self.store)
        self.assertTrue(self.store.reserve(A))
        self.assertTrue(backend.dispatch(A))
        self.assertFalse(self.store.record_terminal(A, 'CANCEL_ACK'))
        self.assertFalse(backend.terminal(A, 'CANCELLED_EXECUTION_ENDED'))
        self.assertFalse(self.store.reserve(B))
        backend.in_execution.remove(A)
        self.assertTrue(backend.terminal(A, 'CANCELLED_EXECUTION_ENDED'))
        self.assertFalse(self.store.record_terminal(A, 'COMPLETED'))
        self.assertTrue(self.store.reserve(B))

    def test_never_started_tombstone_rejects_delayed_submit_after_reopen(self):
        self.assertTrue(self.store.reserve(A))
        self.assertFalse(self.store.record_terminal(A, 'COMPLETED'))
        self.assertTrue(self.reopen().record_terminal(A, 'NEVER_STARTED'))
        self.assertFalse(SyntheticScheduler(self.reopen()).dispatch(A))
        self.assertFalse(self.reopen().reserve(replace(A, generation='generation-2')))
        self.assertTrue(self.reopen().reserve(B))

    def test_claim_races_atomic_never_started_tombstone(self):
        self.assertTrue(self.store.reserve(A))
        at_gate = Barrier(2, timeout=3)

        def dispatch():
            at_gate.wait()
            return self.reopen().claim(A)

        def tombstone():
            at_gate.wait()
            return self.reopen().record_terminal(A, 'NEVER_STARTED')

        with ThreadPoolExecutor(max_workers=2) as pool:
            claim = pool.submit(dispatch)
            retire = pool.submit(tombstone)
            claimed, retired = claim.result(), retire.result()
        self.assertNotEqual(claimed, retired)
        self.assertEqual(self.reopen().status(A), 'RUNNING' if claimed else 'NEVER_STARTED')
        self.assertEqual(self.reopen().reserve(B), retired)

    def test_missing_store_reports_unknown_and_does_not_create_a_replacement(self):
        self.path.unlink()
        self.assertEqual(self.store.status(A), 'UNKNOWN')
        self.assertFalse(self.store.reserve(B))
        self.assertFalse(self.path.exists())
