import contextlib
import importlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.mind = self.root / 'mind'
        self.mind.mkdir()
        self.binding = dict(role='founder', player_id='player.test', world_id='world.test', genesis_id='genesis.test')
        self.manifest = self.root / 'binding.json'
        self.manifest.write_text(json.dumps(dict(schema_version=1, **self.binding)))
        for name in ('persona.json', 'persona.v1.json', 'persona.v2.json', 'identity.json', 'memory.db'):
            value = {'role': 'founder', 'name': 'Existing Name', 'version': 2, 'lessons': ['private preserved history']}
            (self.mind / name).write_text(json.dumps(value))
        self.original = {p.name: p.read_bytes() for p in self.mind.iterdir()}

    def module(self):
        self.assertIsNotNone(importlib.util.find_spec('noema_orin.charter_migration'), 'migration must exist')
        return importlib.import_module('noema_orin.charter_migration')

    def migrate(self, **kwargs):
        return self.module().migrate(self.mind, self.manifest, **self.binding, **kwargs)

    def preserved(self):
        for name, original in self.original.items():
            self.assertEqual((self.mind / name).read_bytes(), original)

    def test_dry_run_apply_idempotence_and_rollback_preserve_identity(self):
        self.assertEqual(self.migrate(), 'WOULD_APPLY')
        self.assertEqual(set(p.name for p in self.mind.iterdir()), set(self.original))
        self.assertEqual(self.migrate(apply=True), 'APPLIED')
        charter = (self.mind / 'charter.json').read_bytes()
        snapshot = (self.mind / 'charter.rollback.json').read_bytes()
        self.assertEqual(self.migrate(apply=True), 'UNCHANGED')
        self.assertEqual((self.mind / 'charter.json').read_bytes(), charter)
        self.assertEqual((self.mind / 'charter.rollback.json').read_bytes(), snapshot)
        self.assertEqual(self.migrate(rollback=True), 'WOULD_ROLLBACK')
        self.assertTrue((self.mind / 'charter.json').exists())
        self.assertEqual(self.migrate(apply=True, rollback=True), 'ROLLED_BACK')
        self.assertFalse((self.mind / 'charter.json').exists())
        self.assertEqual(self.migrate(apply=True, rollback=True), 'UNCHANGED')
        self.preserved()

    def test_rollback_restores_only_prior_disabled_configuration(self):
        prior = dict(schema_version=1, charter_version=1, enabled=False, **self.binding)
        (self.mind / 'charter.json').write_text(json.dumps(prior))
        self.migrate(apply=True)
        (self.mind / 'memory.db').write_text('new memory after migration')
        self.migrate(apply=True, rollback=True)
        self.assertEqual(json.loads((self.mind / 'charter.json').read_text()), prior)
        self.assertEqual((self.mind / 'memory.db').read_text(), 'new memory after migration')

    def test_manifest_mismatch_refuses_every_binding_without_writes(self):
        mod = self.module()
        for key in self.binding:
            args = dict(self.binding, **{key: 'speaker' if key == 'role' else 'wrong'})
            with self.assertRaises(ValueError):
                mod.migrate(self.mind, self.manifest, apply=True, **args)
        self.assertEqual(set(p.name for p in self.mind.iterdir()), set(self.original))
        self.preserved()

    def test_persona_role_mismatch_and_missing_manifest_refuse(self):
        (self.mind / 'persona.json').write_text('{"role":"speaker"}')
        with self.assertRaises(ValueError):
            self.migrate(apply=True)
        self.manifest.unlink()
        with self.assertRaises((ValueError, OSError)):
            self.migrate(apply=True)
        self.assertFalse((self.mind / 'charter.json').exists())

    def test_interrupted_replace_keeps_old_or_valid_new_and_retry_works(self):
        mod = self.module()
        import os
        original_replace = os.replace
        def interrupt(source, destination):
            if Path(destination).name == 'charter.json':
                raise OSError('simulated interruption')
            return original_replace(source, destination)
        with patch.object(mod.os, 'replace', side_effect=interrupt):
            with self.assertRaises(OSError):
                self.migrate(apply=True)
        self.assertFalse((self.mind / 'charter.json').exists())
        self.assertEqual(self.migrate(apply=True), 'APPLIED')
        self.assertTrue(json.loads((self.mind / 'charter.json').read_text())['enabled'])
        self.preserved()

    def test_stale_rollback_and_unknown_existing_configuration_refuse(self):
        self.migrate(apply=True)
        current = json.loads((self.mind / 'charter.json').read_text())
        current['player_id'] = 'different-player'
        (self.mind / 'charter.json').write_text(json.dumps(current))
        with self.assertRaises(ValueError):
            self.migrate(apply=True, rollback=True)
        (self.mind / 'charter.json').write_text('{"private":"do not normalize"}')
        with self.assertRaises(ValueError):
            self.migrate(apply=True)
        self.preserved()

    def test_existing_charter_survives_interrupted_replacement(self):
        mod = self.module()
        prior = dict(schema_version=1, charter_version=1, enabled=False, **self.binding)
        path = self.mind / 'charter.json'
        path.write_text(json.dumps(prior))
        old_bytes = path.read_bytes()
        import os
        original_replace = os.replace
        def interrupt(source, destination):
            if Path(destination).name == 'charter.json':
                raise OSError('interrupted')
            return original_replace(source, destination)
        with patch.object(mod.os, 'replace', side_effect=interrupt):
            with self.assertRaises(OSError):
                self.migrate(apply=True)
        self.assertEqual(path.read_bytes(), old_bytes)
        self.assertEqual(self.migrate(apply=True), 'APPLIED')
        self.assertEqual(self.migrate(apply=True, rollback=True), 'ROLLED_BACK')
        self.assertEqual(json.loads(path.read_text()), prior)
        self.preserved()

    def test_malformed_or_oversized_manifest_and_snapshot_refuse(self):
        for raw in ('[]', '{', 'x' * 5000, '{"schema_version":1,"schema_version":1}'):
            self.manifest.write_text(raw)
            with self.assertRaises((ValueError, OSError)):
                self.migrate(apply=True)
            self.assertFalse((self.mind / 'charter.json').exists())
        self.manifest.write_text(json.dumps(dict(schema_version=1, **self.binding)))
        (self.mind / 'charter.rollback.json').write_text('{"private":"not a snapshot"}')
        with self.assertRaises(ValueError):
            self.migrate(apply=True)
        self.assertFalse((self.mind / 'charter.json').exists())
        self.preserved()

    def test_cli_parse_error_does_not_echo_supplied_private_text(self):
        mod = self.module()
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as stopped:
                mod.main(['--unexpected', 'private-value-never-echo'])
        self.assertEqual(stopped.exception.code, 2)
        self.assertNotIn('private-value-never-echo', out.getvalue() + err.getvalue())
        self.assertEqual(json.loads(out.getvalue()), {'status': 'REFUSED'})

    def test_replacement_after_rename_failure_still_leaves_valid_new_state(self):
        mod = self.module()
        import os
        original_replace = os.replace
        def interrupt(source, destination):
            original_replace(source, destination)
            if Path(destination).name == 'charter.json':
                raise OSError('simulated failure after rename')
        with patch.object(mod.os, 'replace', side_effect=interrupt):
            with self.assertRaises(OSError):
                self.migrate(apply=True)
        self.assertTrue(json.loads((self.mind / 'charter.json').read_text())['enabled'])
        self.assertEqual(self.migrate(apply=True), 'UNCHANGED')
        self.migrate(apply=True, rollback=True)
        self.preserved()

    def test_maintenance_and_symlink_inputs_refuse(self):
        mod = self.module()
        with self.assertRaises(ValueError):
            mod.migrate(self.mind, self.manifest, **dict(self.binding, role='maintenance'), apply=True)
        self.manifest.unlink()
        self.manifest.symlink_to(self.mind / 'persona.json')
        with self.assertRaises((ValueError, OSError)):
            self.migrate(apply=True)
        self.assertFalse((self.mind / 'charter.json').exists())

    def test_cli_emits_only_bounded_status_not_private_values(self):
        mod = self.module()
        args = ['--mind', str(self.mind), '--identity-binding', str(self.manifest)]
        for key, value in self.binding.items():
            args.extend(['--' + key.replace('_', '-'), value])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(mod.main(args), 0)
        self.assertEqual(json.loads(out.getvalue()), {'status': 'WOULD_APPLY'})
        self.assertFalse((self.mind / 'charter.json').exists())
        self.manifest.write_text('{"secret":"never echo this"}')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(mod.main(args + ['--apply']), 2)
        self.assertEqual(json.loads(out.getvalue()), {'status': 'REFUSED'})
