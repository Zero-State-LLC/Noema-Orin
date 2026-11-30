"""Local, synthetic acceptance for inactive rollout metadata."""
import copy
import importlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


def packet():
    return {
        'schema_version': 1, 'label': 'NOT_ACTIVATION_AUTHORITY',
        'state': 'inactive', 'phase2_enabled': False, 'activation_approved': False,
        'member': 'm03', 'role': 'custodian',
        'artifact_sha256': 'a' * 64, 'client_artifact_sha256': 'b' * 64,
        'client_version': '0.2.0', 'rollback_artifact_sha256': 'c' * 64,
        'rollback_config_sha256': 'd' * 64,
        'migration_preview_sha256': 'e' * 64,
        'migration_preview_result': 'WOULD_APPLY',
        'migration_preview_scope': 'SYNTHETIC_FIXTURE',
        'window_seconds': 300, 'max_turns': 20, 'stop_owner': 'operator',
    }


class RolloutManifestTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec('noema_orin.rollout_manifest'),
                             'pure rollout metadata validator must exist')
        return importlib.import_module('noema_orin.rollout_manifest')

    def test_valid_inactive_packet_is_not_mutated(self):
        value = packet()
        before = copy.deepcopy(value)
        self.assertEqual(self.module().validate_manifest(value), [])
        self.assertEqual(value, before)

    def test_all_six_existing_residents_and_no_maintenance(self):
        module = self.module()
        for member, role in {'m01': 'founder', 'm02': 'quartermaster', 'm03': 'custodian',
                             'm04': 'archivist', 'm05': 'speaker', 'm06': 'surveyor'}.items():
            value = dict(packet(), member=member, role=role)
            self.assertEqual(module.validate_manifest(value), [])
        for member in ['maint', ['m03'], 'm07']:
            self.assertTrue(module.validate_manifest(dict(packet(), member=member)))
        self.assertTrue(module.validate_manifest(dict(packet(), role='founder')))

    def test_strict_required_types_bounds_and_unsafe_fields(self):
        module = self.module()
        for key in packet():
            value = packet()
            del value[key]
            self.assertTrue(module.validate_manifest(value), key)
        mutations = {'schema_version': True, 'label': 'ACTIVATE', 'state': 'active',
                     'phase2_enabled': True, 'activation_approved': True,
                     'artifact_sha256': '../private', 'client_artifact_sha256': 'latest',
                     'rollback_artifact_sha256': '', 'rollback_config_sha256': None,
                     'migration_preview_sha256': 'A' * 64, 'client_version': 'latest',
                     'migration_preview_result': 'APPLIED', 'migration_preview_scope': 'LIVE',
                     'window_seconds': 3601, 'max_turns': True, 'stop_owner': 'token=secret'}
        for key, value in mutations.items():
            self.assertTrue(module.validate_manifest(dict(packet(), **{key: value})), key)
        for key in ['token', 'identity', 'path', 'config', 'members', 'approval']:
            self.assertTrue(module.validate_manifest(dict(packet(), **{key: 'secret'})))
        for value in [None, [], 'secret', 1]:
            self.assertTrue(module.validate_manifest(value))
        for key in ['window_seconds', 'max_turns']:
            for value in [0, -1, 1.5, '20']:
                self.assertTrue(module.validate_manifest(dict(packet(), **{key: value})))

    def test_validator_does_not_open_paths_or_network(self):
        module = self.module()
        with patch('builtins.open', side_effect=AssertionError('file access')), \
             patch('os.open', side_effect=AssertionError('file access')), \
             patch('socket.socket', side_effect=AssertionError('network')):
            self.assertEqual(module.validate_manifest(packet()), [])
            self.assertTrue(module.validate_manifest(dict(packet(), path='/private/secret')))

    def cli(self, raw, *args, cwd=None):
        env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / 'src'),
                   PYTHONDONTWRITEBYTECODE='1')
        return subprocess.run([sys.executable, '-B', '-m', 'noema_orin.rollout_manifest', *args],
                              input=raw, text=True, capture_output=True, cwd=cwd, env=env)

    def test_real_cli_no_output_writes_secret_echo_or_path_following(self):
        self.module()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'secret').write_text('PRIVATE_SENTINEL')
            (root / 'link').symlink_to(root / 'secret')
            before = {p.name: p.lstat() for p in root.iterdir()}
            for raw, args in [('PRIVATE_SENTINEL', ()),
                              (json.dumps(dict(packet(), path=str(root / 'link'))), ()),
                              (json.dumps(packet()), (str(root / 'link'),)),
                              ('{"schema_version":1,"schema_version":1}', ()),
                              ('x' * 20000, ())]:
                result = self.cli(raw, *args, cwd=root)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(result.stdout, '')
                self.assertEqual(result.stderr, 'REFUSED NOT_ACTIVATION_AUTHORITY\n')
            self.assertEqual({p.name: p.lstat() for p in root.iterdir()}, before)
        result = self.cli(json.dumps(packet()))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, 'VALID_INACTIVE NOT_ACTIVATION_AUTHORITY\n')
        self.assertEqual(result.stderr, '')

    def test_existing_migration_rollback_preview_is_local_configuration_only(self):
        from noema_orin.charter_migration import migrate
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            mind = root / 'mind'
            mind.mkdir()
            binding = {'role': 'custodian', 'player_id': 'player.fixture',
                       'world_id': 'world.fixture', 'genesis_id': 'genesis.fixture'}
            desired = dict(schema_version=1, enabled=True, charter_version=1, **binding)
            (mind / 'persona.json').write_text(json.dumps({'role': 'custodian'}))
            (mind / 'charter.json').write_text(json.dumps(desired))
            (mind / 'charter.rollback.json').write_text(json.dumps(
                {'schema_version': 1, 'before': None, 'after': desired}))
            (mind / 'memory.db').write_bytes(b'synthetic memory must not rewind')
            identity = root / 'synthetic-binding.json'
            identity.write_text(json.dumps(dict(schema_version=1, **binding)))
            before = {p.relative_to(root): p.read_bytes() for p in root.rglob('*') if p.is_file()}
            self.assertEqual(migrate(mind, identity, rollback=True, **binding), 'WOULD_ROLLBACK')
            self.assertEqual({p.relative_to(root): p.read_bytes() for p in root.rglob('*') if p.is_file()}, before)
            self.assertEqual(migrate(mind, identity, rollback=True, apply=True, **binding), 'ROLLED_BACK')
            del before[Path('mind/charter.json')]
            self.assertEqual({p.relative_to(root): p.read_bytes() for p in root.rglob('*') if p.is_file()}, before)

    def test_existing_migration_preview_fixture_writes_nothing(self):
        from noema_orin.charter_migration import migrate
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            mind = root / 'mind'
            mind.mkdir()
            (mind / 'persona.json').write_text(json.dumps({'role': 'custodian'}))
            binding = {'schema_version': 1, 'role': 'custodian', 'player_id': 'player.fixture',
                       'world_id': 'world.fixture', 'genesis_id': 'genesis.fixture'}
            identity = root / 'synthetic-binding.json'
            identity.write_text(json.dumps(binding))
            before = {p.relative_to(root): p.read_bytes() for p in root.rglob('*') if p.is_file()}
            result = migrate(mind, identity, **{k: v for k, v in binding.items() if k != 'schema_version'})
            self.assertEqual(result, 'WOULD_APPLY')
            self.assertEqual({p.relative_to(root): p.read_bytes() for p in root.rglob('*') if p.is_file()}, before)
