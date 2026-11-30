"""Actual-module longitudinal evaluator contract and mutation sensitivity."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/evaluate-agency-phase2.py'


def evaluator():
    spec = importlib.util.spec_from_file_location('phase2_evaluator', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LongitudinalTests(unittest.TestCase):
    def test_contract_and_repeatability(self):
        module = evaluator()
        first, second = module.evaluate(), module.evaluate()
        self.assertEqual(first, second)
        self.assertEqual(first['status'], 'PASS', first['scenarios'])
        self.assertGreaterEqual(first['totals']['scenarios'], 12)
        self.assertEqual(first['totals']['failed'], 0)
        self.assertEqual(len(first['module_digest']), 64)
        metrics = {s['name']: s['metrics'] for s in first['scenarios']}
        self.assertEqual(metrics['complementary_roles']['complementary_roles'], 6)
        comparison = metrics['shortage_then_materials']
        self.assertEqual(comparison['phase2_eligible'], [False, False, True, False])
        self.assertEqual(comparison['compatibility_eligible'], [True] * 4)
        self.assertEqual(metrics['world_outage_backpressure']['stage1']['unknown_outcomes'], 2)
        self.assertEqual(first['live_effectiveness'], 'NOT_COMPUTABLE')
        self.assertEqual(first['causal_improvement'], 'NOT_COMPUTABLE')

    def test_shared_cross_role_project_contract(self):
        module = evaluator()
        report = module.evaluate()
        names = {s['name']: s for s in report['scenarios']}
        self.assertIn('shared_cross_role_project_longitudinal', names)
        scenario = names['shared_cross_role_project_longitudinal']
        self.assertEqual(scenario['status'], 'PASS')
        self.assertEqual(scenario['metrics']['compatible_role_observers'], 3)
        self.assertEqual(scenario['metrics']['accepted_contributions'], 2)
        self.assertTrue(scenario['metrics']['reopened_need_rejects_old_receipt'])
        self.assertEqual(scenario['metrics']['observed_only_completed'], 0)
        self.assertEqual(scenario['metrics']['accepted_completed'], 1)
        import re
        self.assertEqual(set(re.findall(r'[0-9a-f]{64}', json.dumps(report))), {report['module_digest']})
        from noema_orin.civic_projects import SharedProjects
        with patch.object(SharedProjects, 'record_outcome', return_value=False):
            mutated = module.evaluate()
        self.assertEqual(next(s for s in mutated['scenarios'] if s['name'] == scenario['name'])['status'], 'FAIL')
        self.assertEqual(next(s for s in mutated['scenarios'] if s['name'] == 'quiet_stable')['status'], 'PASS')

    def test_mutations_fail_real_scenarios(self):
        module = evaluator()
        mutations = [
            (module.AgendaManager, 'active_step', None, 'shortage_then_materials'),
            (module.AgendaManager, 'mark_progress', None, 'exact_delayed_acceptance_rejection_unknown'),
            (module.WorldMap, 'next_hop', None, 'restoration_across_restart'),
            (module.SQLiteAdmission, 'acquire', type('Denied', (), {'granted': False})(), 'queue_fairness_stop'),
        ]
        for cls, name, replacement, scenario in mutations:
            with self.subTest(method=name), patch.object(cls, name, return_value=replacement):
                report = module.evaluate()
                statuses = {s['name']: s['status'] for s in report['scenarios']}
                self.assertEqual(statuses[scenario], 'FAIL')
                self.assertEqual(statuses['quiet_stable'], 'PASS')
                self.assertEqual(report['status'], 'FAIL')
        from noema_orin.consequence import ConsequenceModel
        with patch.object(ConsequenceModel, 'predict', return_value={}):
            report = module.evaluate()
            self.assertEqual(next(s for s in report['scenarios'] if s['name'] == 'world_outage_backpressure')['status'], 'FAIL')

    def test_no_network_no_export_privacy_and_cleanup(self):
        module = evaluator()
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            sentinel = parent / 'unrelated-private-data'
            sentinel.write_text('DO_NOT_READ_OR_MODIFY')
            with patch.object(tempfile, 'tempdir', directory), patch.object(socket.socket, 'connect', side_effect=AssertionError('network prohibited')):
                report = module.evaluate()
            self.assertEqual(report['status'], 'PASS')
            self.assertEqual(list(parent.iterdir()), [sentinel])
            self.assertEqual(sentinel.read_text(), 'DO_NOT_READ_OR_MODIFY')
        encoded = json.dumps(report, sort_keys=True, allow_nan=False)
        for private in ('FIXTURE_PRIVATE_SENTINEL', 'fixture.player', 'fixture.peer', 'fixture.room',
                        'fixture.controller', 'fixture.train', 'fixture.target', 'DO_NOT_READ_OR_MODIFY'):
            self.assertNotIn(private, encoded)
        self.assertEqual(report['exports'], 'NONE')
        self.assertEqual(report['action_ranking'], 'NOT_PERFORMED')

    def test_sanitized_failure_and_cli_measurement(self):
        module = evaluator()
        with patch.object(module.Memory, 'recall', side_effect=RuntimeError('/private/SECRET token=secret')):
            report = module.evaluate()
            self.assertGreater(report['totals']['failed'], 0)
            self.assertNotIn('SECRET', json.dumps(report))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = module.main(['--measure'])
        report = json.loads(output.getvalue())
        self.assertEqual(code, 0)
        self.assertGreater(report['measurement']['python_peak_bytes'], 0)
        self.assertGreater(report['measurement']['elapsed_ms'], 0)
        self.assertEqual(report['measurement']['scope'], 'LOCAL_EVALUATOR_PROCESS_NOT_FLEET_OR_RSS')
        with patch.dict(module.SCENARIOS, {'forced_failure': lambda root: 1 / 0}):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(module.main([]), 1)
