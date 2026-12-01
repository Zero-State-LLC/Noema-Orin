"""Deterministic signed-event checks; no model or native executable required."""
from contextlib import closing
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import tempfile
from threading import Thread
import time
import unittest
from unittest.mock import patch

from native_ledger_peer import Peer, UnauthenticatedFrame, sign
from run_cpu_single_hold import FixtureReservation, Key, LaunchRegistry, Ledger, SingleHoldPeer, WorkKey

PUBLICATION = ['P b 1', 'S b 0 1', 'A b', 'F b', 'R 1']


def crash_child(folder):
    """N6a: a real adapter process dies between the witness commit and the #333 write."""
    root = Path(folder)
    witness = Ledger.initialize(root / 'evidence.db', bound=True)
    launch = LaunchRegistry.provision(witness.path, 'cpu').launch('cpu', expected=None)
    key = Key('alice', 'cpu', launch.generation, 'same')
    store = FixtureReservation.initialize(root / 'normative.db')
    peer = SingleHoldPeer(witness, launch, key, store)
    assert witness.reserve(key) and store.reserve(peer.key)
    (root / 'generation').write_text(launch.generation)

    def event(frame):
        return peer.event(peer.authenticate(sign(peer.mac_key, peer.seq + 1, frame)))

    for frame in [f'C 1 0 alice cpu {launch.generation} same', *PUBLICATION]:
        assert event(frame), frame

    def die(*_):
        os.kill(os.getpid(), signal.SIGKILL)

    peer.normative_write = die
    event('W 1')
    raise AssertionError('adapter process survived the injected SIGKILL')


class SingleHoldAdapterTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(folder)
        self.witness = Ledger.initialize(root / 'evidence.db', bound=True)
        self.launches = LaunchRegistry.provision(self.witness.path, 'cpu')
        launch = self.launches.launch('cpu', expected=None)
        self.key = Key('alice', 'cpu', launch.generation, 'same')
        self.path = root / 'normative.db'
        self.store = FixtureReservation.initialize(self.path)
        self.peer = SingleHoldPeer(self.witness, launch, self.key, self.store)
        self.assertTrue(self.witness.reserve(self.key))
        self.assertTrue(self.store.reserve(self.peer.key))

    def event(self, frame):
        return self.peer.event(self.peer.authenticate(sign(self.peer.mac_key, self.peer.seq + 1, frame)))

    def reach_publication(self):
        frames = [f'C 1 0 alice cpu {self.key.generation} same', *PUBLICATION]
        for frame in frames:
            self.assertTrue(self.event(frame), frame)
        self.assertEqual(self.store.status(self.peer.key), 'RUNNING')

    def test_publish_requires_closed_fenced_work(self):
        self.assertTrue(self.event(f'C 1 0 alice cpu {self.key.generation} same'))
        self.assertFalse(self.event('W 1'))
        self.assertEqual(self.store.status(self.peer.key), 'RUNNING')

    def test_authenticated_terminal_updates_exact_store(self):
        self.reach_publication()
        with self.assertRaises(UnauthenticatedFrame):
            self.peer.authenticate(sign(bytes(32), self.peer.seq + 1, 'W 1'))
        self.assertEqual(self.store.status(self.peer.key), 'RUNNING')
        self.assertTrue(self.event('W 1'))
        self.assertEqual(FixtureReservation(self.path).status(self.peer.key), 'COMPLETED')

    def test_late_publication_from_revoked_writer_retains_hold(self):
        self.reach_publication()
        self.launches.launch('cpu', expected=self.key.generation)
        self.assertFalse(self.event('W 1'))
        self.assertEqual(self.witness.state(self.key), 'RETIRED')
        self.assertEqual(FixtureReservation(self.path).status(self.peer.key), 'RUNNING')

    def test_rotation_after_witness_completion_retains_normative_hold(self):
        self.reach_publication()
        event = Peer.event

        def rotate_after_witness(peer, fields):
            self.assertEqual(fields, ['W', '1'])
            accepted = event(peer, fields)
            self.assertTrue(accepted)
            self.assertIsNotNone(self.launches.launch('cpu', expected=self.key.generation))
            return accepted

        with patch.object(Peer, 'event', rotate_after_witness):
            self.assertFalse(self.event('W 1'))
        self.assertEqual(self.witness.state(self.key), 'COMPLETED')
        self.assertEqual(FixtureReservation(self.path).status(self.peer.key), 'RUNNING')

    def test_rotation_after_witness_claim_prevents_authorization(self):
        event = Peer.event

        def rotate_after_witness(peer, fields):
            self.assertEqual(fields[0], 'C')
            accepted = event(peer, fields)
            self.assertTrue(accepted)
            self.assertIsNotNone(self.launches.launch('cpu', expected=self.key.generation))
            return accepted

        with patch.object(Peer, 'event', rotate_after_witness):
            self.assertFalse(self.event(f'C 1 0 alice cpu {self.key.generation} same'))
        self.assertEqual(FixtureReservation(self.path).status(self.peer.key), 'RESERVED')

    def test_registry_lock_is_held_during_normative_publication(self):
        self.reach_publication()
        record = self.store.record_terminal

        def before_record(key, outcome):
            with closing(sqlite3.connect(self.witness.path, timeout=0)) as challenger:
                with self.assertRaises(sqlite3.OperationalError) as error:
                    challenger.execute('BEGIN IMMEDIATE')
                self.assertEqual(error.exception.sqlite_errorcode, sqlite3.SQLITE_BUSY)
            return record(key, outcome)

        with patch.object(self.store, 'record_terminal', before_record):
            self.assertTrue(self.event('W 1'))
        self.assertEqual(FixtureReservation(self.path).status(self.peer.key), 'COMPLETED')
        self.assertIsNotNone(self.launches.launch('cpu', expected=self.key.generation))

    def test_witness_alone_does_not_release(self):
        self.reach_publication()
        with closing(sqlite3.connect(self.path)) as locker:
            locker.execute('BEGIN IMMEDIATE')
            self.assertFalse(self.event('W 1'))
        self.assertEqual(self.peer.normative_tries[-1], ('W', self.peer.normative_attempts))
        self.assertEqual(self.witness.state(self.key), 'COMPLETED')
        self.assertEqual(FixtureReservation(self.path).status(self.peer.key), 'RUNNING')

    # N3: bounded retry of the idempotent #333 write while handling the proof frame.
    def test_transient_busy_publication_is_retried(self):
        self.reach_publication()
        locker = sqlite3.connect(self.path, check_same_thread=False)
        self.addCleanup(locker.close)
        locker.execute('BEGIN IMMEDIATE')
        releaser = Thread(target=lambda: (time.sleep(0.3), locker.rollback()))
        releaser.start()
        self.assertTrue(self.event('W 1'))
        releaser.join()
        op, tries = self.peer.normative_tries[-1]
        self.assertEqual(op, 'W')
        self.assertGreater(tries, 1)
        self.assertEqual(FixtureReservation(self.path).status(self.peer.key), 'COMPLETED')

    def test_transient_busy_claim_is_retried(self):
        locker = sqlite3.connect(self.path, check_same_thread=False)
        self.addCleanup(locker.close)
        locker.execute('BEGIN IMMEDIATE')
        releaser = Thread(target=lambda: (time.sleep(0.3), locker.rollback()))
        releaser.start()
        self.assertTrue(self.event(f'C 1 0 alice cpu {self.key.generation} same'))
        releaser.join()
        self.assertGreater(self.peer.normative_tries[-1][1], 1)
        self.assertEqual(FixtureReservation(self.path).status(self.peer.key), 'RUNNING')

    def test_retry_never_outlives_the_writer(self):
        self.reach_publication()
        calls = []

        def refused(op):
            calls.append(op)
            return False

        def rotate_between_attempts(_):
            # The write lock is released between attempts; rotation lands here.
            self.assertIsNotNone(self.launches.launch('cpu', expected=self.key.generation))

        with patch.object(self.peer, 'normative_write', refused), \
                patch('run_cpu_single_hold.time.sleep', rotate_between_attempts):
            self.assertFalse(self.event('W 1'))
        self.assertEqual(calls, ['W'])
        self.assertEqual(self.peer.normative_tries[-1], ('W', 2))
        self.assertEqual(FixtureReservation(self.path).status(self.peer.key), 'RUNNING')

    # N4: the native empty-prompt tombstone maps to #333 NEVER_STARTED before any claim.
    def test_tombstone_maps_to_never_started(self):
        self.assertFalse(self.store.reserve(WorkKey('bob', 'cpu', self.key.generation, 'fresh')))
        self.assertTrue(self.event(f'T 0 alice cpu {self.key.generation} same'))
        self.assertEqual(self.witness.state(self.key), 'NEVER_STARTED')
        self.assertEqual(FixtureReservation(self.path).status(self.peer.key), 'NEVER_STARTED')
        self.assertTrue(self.store.reserve(WorkKey('bob', 'cpu', self.key.generation, 'fresh')))

    def test_tombstone_after_claim_is_refused(self):
        self.assertTrue(self.event(f'C 1 0 alice cpu {self.key.generation} same'))
        self.assertFalse(self.event(f'T 0 alice cpu {self.key.generation} same'))
        self.assertEqual(FixtureReservation(self.path).status(self.peer.key), 'RUNNING')

    def test_tombstone_from_revoked_writer_retains_reservation(self):
        self.launches.launch('cpu', expected=self.key.generation)
        self.assertFalse(self.event(f'T 0 alice cpu {self.key.generation} same'))
        self.assertEqual(FixtureReservation(self.path).status(self.peer.key), 'RESERVED')

    # N5: one request per launch; other manifest rows are refused, not a crash.
    def test_unknown_manifest_row_is_refused(self):
        self.assertFalse(self.event(f'C 2 1 alice cpu {self.key.generation} same'))
        self.assertFalse(self.event(f'T 1 alice cpu {self.key.generation} same'))
        self.assertEqual(self.peer.normative_tries, [])
        self.assertEqual(self.witness.state(self.key), 'RESERVED')
        self.assertEqual(FixtureReservation(self.path).status(self.peer.key), 'RESERVED')
        self.assertTrue(self.event(f'C 1 0 alice cpu {self.key.generation} same'))

    # N6c: the #333 store unavailable at claim or at publication.
    def test_store_missing_at_claim_denies(self):
        aside = self.path.with_suffix('.aside')
        self.path.rename(aside)
        self.assertFalse(self.event(f'C 1 0 alice cpu {self.key.generation} same'))
        aside.rename(self.path)
        self.assertEqual(FixtureReservation(self.path).status(self.peer.key), 'RESERVED')

    def test_store_missing_at_publication_retains_hold(self):
        self.reach_publication()
        aside = self.path.with_suffix('.aside')
        self.path.rename(aside)
        self.assertFalse(self.event('W 1'))
        self.assertFalse(self.path.exists())  # opening never creates a store
        aside.rename(self.path)
        self.assertEqual(self.witness.state(self.key), 'COMPLETED')
        self.assertEqual(FixtureReservation(self.path).status(self.peer.key), 'RUNNING')

    # N6a and PRISM 1: a real process crash after the witness commit, then a restart.
    def test_adapter_crash_after_witness_commit_is_never_repaired_from_witness(self):
        with tempfile.TemporaryDirectory() as folder:
            child = subprocess.run([sys.executable, '-B', __file__, 'crash-child', folder],
                                   env=os.environ, capture_output=True, timeout=30)
            self.assertEqual(child.returncode, -signal.SIGKILL, child.stderr.decode())
            root = Path(folder)
            generation = (root / 'generation').read_text()
            key = Key('alice', 'cpu', generation, 'same')
            witness, store = Ledger(root / 'evidence.db'), FixtureReservation(root / 'normative.db')
            self.assertEqual(witness.state(key), 'COMPLETED')
            work = WorkKey('alice', 'cpu', generation, 'same')
            self.assertEqual(store.status(work), 'RUNNING')
            # Restart: a replacement adapter on the same files has no path from
            # witness COMPLETED to a #333 write, and fresh work stays blocked.
            replacement = LaunchRegistry(witness.path).launch('cpu', expected=generation)
            fresh = Key('bob', 'cpu', replacement.generation, 'fresh')
            restarted = SingleHoldPeer(witness, replacement, fresh, store)
            self.assertTrue(witness.reserve(fresh))
            self.assertFalse(store.reserve(restarted.key))
            frame = f'C 1 0 bob cpu {replacement.generation} fresh'
            self.assertFalse(restarted.event(restarted.authenticate(sign(restarted.mac_key, 1, frame))))
            self.assertEqual(store.status(work), 'RUNNING')
            self.assertEqual(witness.state(key), 'COMPLETED')


if __name__ == '__main__':
    if sys.argv[1:2] == ['crash-child']:
        crash_child(sys.argv[2])
    else:
        unittest.main()
