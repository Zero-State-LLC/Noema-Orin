"""Disposable rollback: configuration can revert; history and receipts cannot."""
import json
import unittest

from noema_orin.charter_migration import migrate
from noema_orin.rollout_evidence import FixtureWindow
from noema_orin.terminal_reservation import FixtureReservation
from rehearsal_gate import eligible_selected_turn
from gate_fixtures import BEFORE, HEALTHY, KEY, temp_root


BINDING = dict(role='custodian', player_id='player.fixture.m03', world_id='world.fixture',
               genesis_id='genesis.fixture')


class RollbackRehearsal(unittest.TestCase):
    def setUp(self):
        root = temp_root(self)
        self.mind = root / 'mind-fixture'
        self.stage = root / 'staged-sentinel'
        self.resident = root / 'resident-sentinel'
        for directory in (self.mind, self.stage, self.resident):
            directory.mkdir()
        (self.mind / 'persona.json').write_text(json.dumps({'role': BINDING['role']}))
        (self.mind / 'identity.json').write_text(json.dumps(BINDING))
        (self.mind / 'journal.jsonl').write_text('{"cycle":1,"canonical_receipt":"fixture-1"}\n')
        (self.stage / 'artifact.marker').write_text('fixture candidate bytes')
        (self.resident / 'service.marker').write_text('fixture service bytes')
        self.binding_path = root / 'trusted-fixture-binding.json'
        self.binding_path.write_text(json.dumps(dict(schema_version=1, **BINDING)))
        self.charter = self.mind / 'charter.json'
        self.prior = dict(schema_version=1, charter_version=1, enabled=False, **BINDING)
        self.charter.write_text(json.dumps(self.prior))
        self.store_path = root / 'terminal.db'
        self.store = FixtureReservation.initialize(self.store_path)
        self.assertTrue(self.store.reserve(KEY))
        self.assertTrue(self.store.claim(KEY))
        self.assertTrue(self.store.record_terminal(KEY, 'COMPLETED'))
        self.window = FixtureWindow(start=0, duration=20, max_turns=10)
        self.assertEqual(self.migration(), 'APPLIED')
        self.assertTrue(self.turn(1))

    def turn(self, now, stopped=False):
        return eligible_selected_turn(self.window, now=now, stopped=stopped, mind=self.mind, **BINDING,
                                      store_path=self.store_path, expected=KEY, first=BEFORE, last=HEALTHY,
                                      boot='synthetic-boot', now_us=2010, max_age_us=100,
                                      max_interval_us=2000, some_limit=5, full_limit=2)

    def migration(self, *, rollback=False, apply=True):
        return migrate(self.mind, self.binding_path, **BINDING, apply=apply, rollback=rollback)

    def protected_bytes(self):
        files = [self.binding_path, self.store_path]
        for directory in (self.mind, self.stage, self.resident):
            files.extend(path for path in directory.iterdir() if path != self.charter)
        return {path: path.read_bytes() for path in files}

    def test_withdraw_then_restore_preserves_later_history(self):
        with (self.mind / 'journal.jsonl').open('a') as stream:
            stream.write('{"cycle":2,"canonical_receipt":"fixture-2"}\n')
        before = self.protected_bytes()
        self.assertFalse(self.turn(2, stopped=True))
        self.assertEqual(self.migration(rollback=True, apply=False), 'WOULD_ROLLBACK')
        self.assertTrue(json.loads(self.charter.read_text())['enabled'])
        self.assertEqual(self.migration(rollback=True), 'ROLLED_BACK')
        self.assertEqual(json.loads(self.charter.read_text()), self.prior)
        self.assertEqual(self.migration(rollback=True), 'UNCHANGED')
        self.assertFalse(self.turn(3))
        self.assertEqual(self.protected_bytes(), before)
        self.assertEqual(FixtureReservation(self.store_path).status(KEY), 'COMPLETED')

    def test_wrong_binding_after_stop_never_reselects(self):
        self.assertFalse(self.turn(2, stopped=True))
        active = self.charter.read_bytes()
        self.binding_path.write_text(json.dumps(dict(schema_version=1, **(BINDING | {'genesis_id': 'wrong'}))))
        before = self.protected_bytes()
        with self.assertRaisesRegex(ValueError, 'identity binding mismatch'):
            self.migration(rollback=True)
        self.assertEqual(self.charter.read_bytes(), active)
        self.assertEqual(self.protected_bytes(), before)
        self.assertFalse(self.turn(3))


    # #344 N1: rollback alone, with no stop, denies the next turn through the charter check.
    def test_rollback_without_stop_denies_turns(self):
        self.assertTrue(self.turn(2))  # control: enabled charter, open window
        self.assertEqual(self.migration(rollback=True), 'ROLLED_BACK')
        self.assertIs(json.loads(self.charter.read_text())['enabled'], False)
        self.assertFalse(self.turn(3))
        self.assertFalse(self.turn(4))
        # The window itself is still open: only the disabled charter denies.
        self.assertTrue(self.window.permit_effect(now=5, stopped=False))
        self.assertEqual(FixtureReservation(self.store_path).status(KEY), 'COMPLETED')

    def test_unreadable_or_non_boolean_charter_denies_turns(self):
        self.charter.write_text('{"enabled": "true"}')
        self.assertFalse(self.turn(2))
        self.charter.write_text('not json')
        self.assertFalse(self.turn(3))
        self.charter.unlink()
        self.assertFalse(self.turn(4))
        self.assertTrue(self.window.permit_effect(now=5, stopped=False))

    def test_rejects_charters_the_canonical_loader_rejects(self):
        enabled = json.loads(self.charter.read_text())
        malformed = {
            'missing schema': '{"enabled": true}',
            'duplicate field': '{"enabled": false,' + json.dumps(enabled)[1:],
            'wrong scope': json.dumps(enabled | {'genesis_id': 'other'}),
            'deep nesting': '{"enabled": true, "other":' + '[' * 2000 + '0' + ']' * 2000 + '}',
        }
        for label, text in malformed.items():
            with self.subTest(label=label):
                self.charter.write_text(text)
                self.assertFalse(self.turn(2))
        foreign = self.mind.parent / 'other-charter.json'
        foreign.write_text(json.dumps(enabled))
        self.charter.unlink()
        self.charter.symlink_to(foreign)
        self.assertFalse(self.turn(2))
        self.assertTrue(self.window.permit_effect(now=3, stopped=False))


if __name__ == '__main__':
    unittest.main()
