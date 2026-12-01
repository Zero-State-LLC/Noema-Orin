"""Deterministic signed-event checks; no model or native executable required."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from native_ledger_peer import Peer, UnauthenticatedFrame, sign
from run_cpu_single_hold import FixtureReservation, Key, LaunchRegistry, Ledger, SingleHoldPeer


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
        frames = [f'C 1 0 alice cpu {self.key.generation} same', 'P b 1', 'S b 0 1', 'A b', 'F b', 'R 1']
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
        self.assertEqual(self.witness.state(self.key), 'COMPLETED')
        self.assertEqual(FixtureReservation(self.path).status(self.peer.key), 'RUNNING')


if __name__ == '__main__':
    unittest.main()
