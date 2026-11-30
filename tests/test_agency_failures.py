"""Failure injection at real local agency boundaries, never against a live world."""

import contextlib
import io
import json
from pathlib import Path
import signal
import tempfile
import unittest
from unittest.mock import Mock, patch

from noema_orin.charter_migration import migrate
from noema_orin.charters import load_active_charter
from noema_orin.players import PacedAdapter, StopFlag
from noema_orin.roles import role_for

try:
    from noema_client.types import ActionProposal
except ImportError:
    ActionProposal = None


class HumanStopFailureTests(unittest.TestCase):
    def test_actual_sigterm_prevents_first_decision(self):
        stop = StopFlag(poll=0.001)
        inner = Mock()
        paced = PacedAdapter(inner, stop, pause=0)
        original = signal.signal(signal.SIGTERM, lambda *_: stop.set())
        try:
            signal.raise_signal(signal.SIGTERM)
            self.assertTrue(stop.is_set())
            self.assertIsNone(paced.decide({'canonical': {}}))
            self.assertEqual(paced.declined, 'stop')
            inner.decide.assert_not_called()
        finally:
            signal.signal(signal.SIGTERM, original)

    def test_actual_sigterm_after_a_turn_prevents_all_further_decisions(self):
        stop = StopFlag(poll=0.001)
        inner = Mock()
        first = object()
        inner.decide.return_value = first
        paced = PacedAdapter(inner, stop, pause=60)
        self.assertIs(paced.decide({'canonical': {}}), first)
        original = signal.signal(signal.SIGTERM, lambda *_: stop.set())
        try:
            signal.raise_signal(signal.SIGTERM)
            self.assertIsNone(paced.decide({'canonical': {}}))
            paced.begin()  # A session reset must not clear the operator's stop.
            self.assertIsNone(paced.decide({'canonical': {}}))
            self.assertEqual(inner.decide.call_count, 1)
        finally:
            signal.signal(signal.SIGTERM, original)


class ConfigurationFailureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.mind = Path(self.temp.name)
        self.binding = dict(role='founder', player_id='player.fixture', world_id='world.fixture', genesis_id='genesis.fixture')
        self.config = dict(schema_version=1, charter_version=1, enabled=True, **self.binding)
        self.manifest = self.mind / 'binding.json'
        self.manifest.write_text(json.dumps(dict(schema_version=1, **self.binding)))
        persona = {'name': 'Unchanged Name', 'role': 'founder', 'version': 7, 'lessons': ['retained-history']}
        for name in ('persona.json', 'persona.v1.json', 'persona.v7.json', 'identity.json', 'memory.fixture'):
            (self.mind / name).write_text(json.dumps(persona))
        self.original = {p.name: p.read_bytes() for p in self.mind.iterdir()}

    def assert_identity_unchanged(self):
        for name, raw in self.original.items():
            self.assertEqual((self.mind / name).read_bytes(), raw, name)

    def test_malformed_charters_never_activate_or_get_normalized_by_migration(self):
        malformed = ('{', '[]', 'x' * 5000,
                     json.dumps(dict(self.config, enabled=1)),
                     json.dumps(dict(self.config, schema_version=True)),
                     json.dumps(dict(self.config, private_prompt='not permitted')))
        for raw in malformed:
            with self.subTest(shape=raw[:1], length=len(raw)):
                path = self.mind / 'charter.json'
                path.write_text(raw)
                self.assertIsNone(load_active_charter(self.mind, **self.binding))
                with self.assertRaises((OSError, ValueError)):
                    migrate(self.mind, self.manifest, apply=True, **self.binding)
                self.assertEqual(path.read_text(), raw)
                self.assertFalse((self.mind / 'charter.rollback.json').exists())
                self.assert_identity_unchanged()

    def test_apply_and_rollback_cannot_change_identity_or_permissions(self):
        permissions = role_for('founder')
        self.assertEqual(migrate(self.mind, self.manifest, apply=True, **self.binding), 'APPLIED')
        self.assertIsNotNone(load_active_charter(self.mind, **self.binding))
        self.assertEqual(role_for('founder'), permissions)
        self.assert_identity_unchanged()
        self.assertEqual(migrate(self.mind, self.manifest, apply=True, rollback=True, **self.binding), 'ROLLED_BACK')
        self.assertIsNone(load_active_charter(self.mind, **self.binding))
        self.assertEqual(role_for('founder'), permissions)
        self.assert_identity_unchanged()

    def test_each_identity_mismatch_refuses_without_changing_identity(self):
        for key in self.binding:
            wrong = dict(self.binding, **{key: 'speaker' if key == 'role' else 'mismatched'})
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    migrate(self.mind, self.manifest, apply=True, **wrong)
                self.assertFalse((self.mind / 'charter.json').exists())
                self.assert_identity_unchanged()


@unittest.skipIf(ActionProposal is None, 'needs official noema_client')
class JournalFailureIntegrationTests(unittest.TestCase):
    def setUp(self):
        from noema_orin.memory import Memory
        from noema_orin.orin_adapter import OrinAdapter
        from noema_orin.outcome_memory import OutcomeJournal
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.mind = Path(self.temp.name)
        self.adapter = OrinAdapter(base_url='http://127.0.0.1:1', model='fixture', brief='fixture')
        self.adapter.memory = Memory(self.mind)
        self.addCleanup(self.adapter.memory.close)
        self.adapter.mind_dir = self.mind
        self.journal = OutcomeJournal(self.mind)
        self.journal.begin_session()
        self.adapter.outcome_journal = self.journal
        self.canonical = {'self': 'player.fixture', 'sequence': 10, 'cycle': 3,
                          'world_id': 'world.fixture', 'genesis_id': 'genesis.fixture',
                          'location': {'room_id': 'room.fixture', 'entities': [], 'exits': []},
                          'resources': {'energy': 50, 'attention': 8, 'compute': 40, 'storage': 10},
                          'affordances': [], 'organizations': []}

    def test_journal_disk_failure_stops_proposal_before_submission_or_success(self):
        path = self.mind / 'outcome-journal.json'
        before = path.read_bytes()
        proposal = ActionProposal(action='RECONSTRUCT_PUBLISH', arguments={'subject_ref': 'entity.fixture'})
        submit = Mock()
        with patch.object(self.adapter, '_menu', return_value=[]), \
                patch.object(self.adapter, '_plan', return_value=proposal), \
                patch('noema_orin.outcome_memory.os.replace', side_effect=OSError('injected disk write failure')), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(OSError):
                submit(self.adapter.decide({'canonical': self.canonical}))
        submit.assert_not_called()
        self.assertEqual(path.read_bytes(), before, 'durable journal remains the prior valid JSON')
        json.loads(path.read_text())
        self.assertEqual(self.journal.telemetry['accepted'], 0)
        self.assertEqual(list(self.adapter.memory.db.execute("SELECT text FROM facts WHERE kind='published'")), [])

    def test_malformed_charter_clears_previously_active_runtime_charter(self):
        binding = dict(role='founder', player_id='player.fixture', world_id='world.fixture', genesis_id='genesis.fixture')
        path = self.mind / 'charter.json'
        path.write_text(json.dumps(dict(schema_version=1, charter_version=1, enabled=True, **binding)))
        self.adapter._update_charter(self.canonical, 'founder')
        self.assertIsNotNone(self.adapter.active_charter)
        path.write_text('{')
        self.adapter._update_charter(self.canonical, 'founder')
        self.assertIsNone(self.adapter.active_charter)
        self.assertNotEqual(self.adapter.charter_state, 'active')
