import dataclasses
import importlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path


class CharterTests(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec('noema_orin.charters'), 'charter registry must exist')
        return importlib.import_module('noema_orin.charters')

    def test_registry_preserves_internal_roles_and_bounds_metadata(self):
        mod = self.module()
        roles = ('founder', 'quartermaster', 'custodian', 'archivist', 'speaker', 'surveyor')
        for role in roles:
            charter = mod.get_charter(role)
            self.assertEqual(charter.role, role)
            self.assertEqual(charter.version, 1)
            self.assertTrue(charter.persistent_mission)
            self.assertTrue(charter.personal_ambition)
            self.assertTrue(1 <= len(charter.objectives) <= 4)
            for objective in charter.objectives:
                self.assertTrue(objective.evidence_requirements)
                self.assertTrue(1 <= objective.max_steps <= 12)
                self.assertTrue(1 <= objective.expires_after_cycles <= 100)
            with self.assertRaises(dataclasses.FrozenInstanceError):
                charter.role = 'speaker'
        self.assertEqual(mod.get_charter('founder').presentation, 'Civic Steward')
        self.assertIsNone(mod.get_charter('maintenance'))
        with self.assertRaises(ValueError):
            mod.get_charter('unknown')

    def test_activation_is_explicit_versioned_and_identity_bound(self):
        mod = self.module()
        binding = dict(role='founder', player_id='player.test', world_id='world.test', genesis_id='genesis.test')
        with tempfile.TemporaryDirectory() as root:
            mind = Path(root)
            self.assertIsNone(mod.load_active_charter(mind, **binding))
            config = dict(schema_version=1, enabled=True, charter_version=1, **binding)
            path = mind / 'charter.json'
            path.write_text(json.dumps(config))
            self.assertEqual(mod.load_active_charter(mind, **binding), mod.get_charter('founder'))
            for key in binding:
                wrong = dict(binding, **{key: 'speaker' if key == 'role' else 'wrong'})
                self.assertIsNone(mod.load_active_charter(mind, **wrong))
            for patch in ({'enabled': False}, {'enabled': 1}, {'charter_version': 2}, {'schema_version': True}, {'prompt': 'private'}):
                path.write_text(json.dumps(dict(config, **patch)))
                self.assertIsNone(mod.load_active_charter(mind, **binding))
            for bad in ('{', '[]', 'x' * 5000, '{"enabled":true,"enabled":false}'):
                path.write_text(bad)
                self.assertIsNone(mod.load_active_charter(mind, **binding))

    def test_symlink_config_fails_closed(self):
        mod = self.module()
        binding = dict(role='founder', player_id='p', world_id='w', genesis_id='g')
        with tempfile.TemporaryDirectory() as root:
            mind = Path(root)
            other = mind / 'other.json'
            other.write_text(json.dumps(dict(schema_version=1, enabled=True, charter_version=1, **binding)))
            (mind / 'charter.json').symlink_to(other)
            self.assertIsNone(mod.load_active_charter(mind, **binding))
