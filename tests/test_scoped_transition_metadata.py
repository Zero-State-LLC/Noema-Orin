"""Synthetic private-log integration. No official client, network or real logs."""
import copy
from dataclasses import asdict
import inspect
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from noema_orin.consequence_eval import evaluate, load_local
from noema_orin.scope import PersistenceScope
from noema_orin.transitions import SCHEMA_VERSION, TransitionLog, iter_labelled


def scope(**changes):
    fields = dict(world_id='fixture.world', genesis_id='fixture.genesis', profile='hosted',
                  protocol='fixture.v1', controller_id='fixture.controller', player_id='fixture.player')
    return PersistenceScope(**(fields | changes))


def canonical(**changes):
    return dict(world_id='fixture.world', genesis_id='fixture.genesis', self='fixture.player',
                sequence=1, resources={'energy': 8}, location={'room_id': 'fixture.room'},
                affordances=[{'action': 'WAIT', 'available': True}], **changes)


def proposal():
    return NS(action='WAIT', target_id=None, arguments={'private': 'ARG_SENTINEL'})


def accepted():
    return NS(ok=True, reason=None, failure=None, proposal=proposal(),
              result=NS(ok=True, error=None))


def expected_scope():
    return ('hosted', 'fixture.world', 'fixture.genesis', 'fixture.v1',
            'fixture.controller', 'fixture.player')


class ScopedTransitionMetadataTests(unittest.TestCase):
    def test_constructor_exposes_optional_explicit_scope(self):
        params = inspect.signature(TransitionLog).parameters
        self.assertIn('scope', params, 'scoped transition metadata must be explicit, not ambient')
        self.assertIsNone(params['scope'].default)

    def test_actual_log_fits_evaluator_without_mutating_canonical(self):
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory)
            log = TransitionLog(mind, scope=scope())
            observation = canonical()
            original = copy.deepcopy(observation)
            with patch('noema_orin.transitions.time.time', return_value=100):
                log.new_session()
                for _ in range(6):
                    log.append(canonical=observation, proposal=proposal(), source='synthetic')
                self.assertEqual(log.record_outcomes([accepted() for _ in range(6)]), 6)
            with patch('noema_orin.transitions.time.time', return_value=200):
                log.new_session()
                log.append(canonical=observation, proposal=proposal(), source='synthetic')
                self.assertEqual(log.record_outcomes([accepted()]), 1)
            self.assertEqual(observation, original)
            rows = load_local(mind)
            self.assertEqual(len(rows), 7)
            self.assertTrue(all(row.scope == expected_scope() for row in rows))
            self.assertTrue(all(row.version == SCHEMA_VERSION == 1 for row in rows))
            report = evaluate(rows)
            self.assertEqual(report['status'], 'SCORED')
            self.assertEqual((report['train_turns'], report['evaluation_turns']), (6, 1))
            self.assertEqual(report['brier'], .125 ** 2)
            self.assertEqual(report['baseline_brier'], 0)
            for private in ('fixture.world', 'fixture.genesis', 'fixture.player',
                            'fixture.controller', 'fixture.room', 'ARG_SENTINEL'):
                self.assertNotIn(private, json.dumps(report))
            self.assertEqual(len(list(iter_labelled(mind))), 7, 'existing reader remains compatible')

    def test_missing_or_mismatched_canonical_identity_abstains_before_write(self):
        observations = []
        original = canonical()
        for key in ('world_id', 'genesis_id', 'self'):
            observations.append({k: v for k, v in original.items() if k != key})
            observations.append(original | {key: 'fixture.other'})
        observations += [original | {'world': 'fixture.other'},
                         original | {'genesis_hash': 'fixture.other'},
                         original | {'player_id': 'fixture.other'},
                         original | {'profile': 'offline-spark'},
                         original | {'protocol': 'fixture.other'},
                         original | {'protocol_version': 'fixture.other'},
                         original | {'controller_id': 'fixture.other'}]
        for observation in observations:
            with self.subTest(fields=sorted(observation)), tempfile.TemporaryDirectory() as directory:
                log = TransitionLog(Path(directory), scope=scope())
                before = copy.deepcopy(observation)
                log.append(canonical=observation, proposal=proposal(), source='synthetic')
                self.assertEqual(list(Path(directory).iterdir()), [], 'scope failure must not write a row')
                self.assertEqual(log.turn, 0)
                self.assertEqual(log.record_outcomes([accepted()]), 0)
                self.assertEqual(observation, before)

    def test_bad_scope_type_rejected_not_coerced(self):
        for invalid in ({}, expected_scope(), NS(**asdict(scope()))):
            with self.subTest(kind=type(invalid).__name__), tempfile.TemporaryDirectory() as directory:
                with self.assertRaises((ValueError, TypeError)):
                    TransitionLog(Path(directory), scope=invalid)
                self.assertEqual(list(Path(directory).iterdir()), [])

    def test_legacy_constructor_keeps_schema_and_missing_metadata_unknown(self):
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory)
            log = TransitionLog(mind)
            observation = canonical()
            log.append(canonical=observation, proposal=proposal(), source='synthetic')
            rows = [json.loads(line) for line in log.path.read_text().splitlines()]
            self.assertEqual(rows[0]['v'], 1)
            self.assertEqual(rows[0]['obs'], observation)
            loaded = load_local(mind)
            self.assertEqual(len(loaded), 1)
            self.assertEqual(evaluate(loaded)['status'], 'NOT_COMPUTABLE')

    def test_environment_does_not_invent_scope(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict('os.environ', {'NOEMA_PROFILE': 'hosted',
                                          'NOEMA_CONTROLLER_ID': 'fixture.controller',
                                          'NOEMA_PROTOCOL': 'fixture.v1'}):
                log = TransitionLog(Path(directory))
                log.append(canonical=canonical(), proposal=proposal(), source='synthetic')
                self.assertNotEqual(load_local(Path(directory))[0].scope, expected_scope())


    def test_alias_only_observed_identity_is_validated_not_invented(self):
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory)
            log = TransitionLog(mind, scope=scope())
            observation = canonical()
            for primary, alias in (('world_id', 'world'), ('genesis_id', 'genesis_hash'), ('self', 'player_id')):
                observation[alias] = observation.pop(primary)
            original = copy.deepcopy(observation)
            log.append(canonical=observation, proposal=proposal(), source='synthetic')
            rows = load_local(mind)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].scope, expected_scope())
            self.assertEqual(observation, original)


    def test_rejected_observation_does_not_shift_outcome_join(self):
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory)
            log = TransitionLog(mind, scope=scope())
            log.append(canonical=canonical(), proposal=proposal(), source='synthetic')
            log.append(canonical=canonical() | {'self': 'fixture.other-player'},
                       proposal=proposal(), source='synthetic')
            log.append(canonical=canonical() | {'sequence': 2}, proposal=proposal(), source='synthetic')
            self.assertEqual(log.turn, 2)
            self.assertEqual(log.record_outcomes([accepted(), accepted()]), 2)
            rows = load_local(mind)
            self.assertEqual([row.turn for row in rows], [0, 1])
            self.assertTrue(all(row.labelled[3] == {'ok': True} for row in rows))
            self.assertNotIn('fixture.other-player', log.path.read_text())


if __name__ == '__main__':
    unittest.main()
