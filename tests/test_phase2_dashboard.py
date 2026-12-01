"""Bounded Phase II telemetry, never private payload reflection or authority."""
import json
from pathlib import Path
import tempfile
import unittest

from noema_orin.dashboard.agency import agency_summary, project_phase2, summarize_phase2_agenda


class Phase2DashboardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.mind = Path(self.tmp.name)

    def write(self, name, value):
        (self.mind / name).write_text(json.dumps(value))

    def summary(self):
        result = agency_summary(self.mind, role='founder')
        self.assertIn('phase2', result)
        return result

    def test_legacy_agenda_is_not_phase2_proof(self):
        self.write('agenda.json', {'steps': [{'depends_on': ['secret'],
                    'project': {'project_id': 'secret'}}],
                    'metadata': {'admission': {'status': 'admitted', 'active_count': 1}}})
        result = self.summary()['phase2']
        self.assertEqual(result['planning']['status'], 'NOT_COMPUTABLE')
        self.assertEqual(result['planning']['project_count'], 0)
        self.assertEqual(result['admission']['status'], 'NOT_COMPUTABLE')

    def test_redacted_pulse_is_bounded_and_never_authority(self):
        secret = 'PRIVATE_PULSE_SENTINEL/path/player'
        raw = {'planning': {'status': 'available', 'project_count': 3,
                           'dependency_count': 10**90, 'milestone_count': 4,
                           'milestone_verified_count': 100,
                           'blocked_reasons': {'dependency_pending': 2, secret: secret}},
               'relationships': {'status': 'INFERRED', 'categories': {'cooperation': 2}},
               'admission': {'status': 'queued', 'waiting_count': 2, 'active_count': True},
               'evaluation': {'status': 'evaluated', 'sample_count': 12},
               'charter': {'status': 'active'}, 'prompt': secret}
        self.write('agency-status.json', raw)
        result = self.summary()
        self.assertNotIn(secret, json.dumps(result))
        self.assertEqual(result['phase2']['planning']['project_count'], 3)
        self.assertEqual(result['phase2']['planning']['dependency_count'], 20)
        self.assertEqual(result['phase2']['planning']['milestone_verified_count'], 4)
        self.assertEqual(result['charter']['status'], 'not_configured')
        (self.mind / 'agency-status.json').write_text(' ' * 16385)
        self.assertEqual(self.summary()['phase2']['planning']['status'], 'NOT_COMPUTABLE')
        (self.mind / 'agency-status.json').unlink()
        self.write('private.json', raw)
        (self.mind / 'agency-status.json').symlink_to(self.mind / 'private.json')
        self.assertEqual(self.summary()['phase2']['planning']['status'], 'NOT_COMPUTABLE')

    def test_private_plan_fields_are_aggregate_only(self):
        secret = 'PRIVATE_SENTINEL<script>/private/path token player.secret'
        self.write('agenda.json', {'steps': [
            {'goal_kind': 'REPAIR_INFRA', 'status': 'suspended',
             'depends_on': [secret], 'blocked_reason': 'dependency_pending',
             'project': {'project_id': secret, 'need': secret},
             'milestones': {secret: 'observed', 'other': 'pending'},
             'evidence': {'label': 'OBSERVED', 'sequence': 3}},
            {'status': 'blocked', 'blocked_reason': secret, 'project': {'project_id': secret},
             'milestones': {'unverified': 'observed'}, 'evidence': {'label': 'INFERRED'}}],
            'metadata': {'private': {'prompt': secret}}})
        self.write('agency-status.json', summarize_phase2_agenda(json.loads((self.mind / 'agenda.json').read_text())))
        result = self.summary()
        self.assertNotIn(secret, json.dumps(result))
        p = result['phase2']['planning']
        self.assertEqual(p['dependency_count'], 1)
        self.assertEqual(p['project_count'], 1)
        self.assertEqual(p['milestone_verified_count'], 1)
        self.assertEqual(p['blocked_reasons']['dependency_pending'], 1)
        self.assertEqual(p['blocked_reasons']['other'], 1)
        self.assertEqual(result['goals'][0]['status'], 'suspended')

    def test_missing_malformed_oversized_and_boolean_counts(self):
        for value in (None, [], {'steps': 'private', 'metadata': []},
                      {'steps': [{'depends_on': [1] * 1000, 'milestones': []}],
                       'metadata': {'admission': {'waiting_count': True, 'status': ['private']}}}):
            if value is not None:
                self.write('agenda.json', value)
            result = self.summary()['phase2']
            self.assertLess(len(json.dumps(result)), 3000)
            self.assertEqual(result['evaluation']['status'], 'NOT_COMPUTABLE')
        (self.mind / 'agenda.json').write_text(' ' * 700001)
        self.assertEqual(self.summary()['phase2']['planning']['status'], 'NOT_COMPUTABLE')

    def test_accepted_is_not_useful_and_public_ready_is_not_activation(self):
        self.write('outcome-journal.json', {'v': 1, 'pending': [], 'abandoned': [],
                                           'counters': {'accepted': 100}})
        self.write('charter.json', {'enabled': True, 'ready': True, 'genesis_id': 'private'})
        self.write('agenda.json', {'metadata': {'ready': True, 'active': True}})
        result = self.summary()
        self.assertEqual(result['charter']['status'], 'configured_not_active')
        self.assertEqual(
            result['useful_outcomes'],
            {'status': 'NOT_COMPUTABLE', 'count': None, 'numerator': 0, 'denominator': 0, 'source': 'canonical_receipts'},
        )
        self.assertEqual(result['phase2']['evaluation']['status'], 'NOT_COMPUTABLE')

    def test_lists_and_nested_objects_never_become_labels(self):
        for bad in ([], {}, True, -1, 3.5, None):
            self.write('agenda.json', {'steps': [{'goal_kind': bad, 'status': bad,
                'blocked_reason': bad, 'project': {'project_id': bad},
                'evidence': {'label': bad, 'sequence': bad}, 'milestones': {'x': bad}}],
                'metadata': {'relationships': {'status': bad, 'categories': {'cooperation': bad}},
                             'admission': {'status': bad, 'waiting_count': bad},
                             'stage1_evaluation': {'status': bad, 'sample_count': bad}}})
            self.write('agency-status.json', {'relationships': {'status': bad, 'categories': {'cooperation': bad}},
                                             'admission': {'status': bad, 'waiting_count': bad},
                                             'evaluation': {'status': bad, 'sample_count': bad}})
            result = self.summary()['phase2']
            self.assertEqual(project_phase2(project_phase2(bad)), project_phase2(bad))
            self.assertEqual(result['relationships']['status'], 'NOT_COMPUTABLE')
            self.assertEqual(result['relationships']['categories']['cooperation'], 0)
            self.assertEqual(result['admission']['status'], 'NOT_COMPUTABLE')
            self.assertEqual(result['evaluation']['sample_count'], 0)

    def test_retained_plan_bounds_and_noncanonical_milestones(self):
        row = {'status': 'blocked', 'depends_on': ['private'] * 100,
               'blocked_reason': 'manual:private',
               'project': {'project_id': 'private'},
               'milestones': {str(i): 'observed' for i in range(100)},
               'evidence': {'label': 'INFERRED', 'sequence': 12}}
        self.write('agenda.json', {'steps': [row] * 100})
        self.write('agency-status.json', summarize_phase2_agenda({'steps': [row] * 100}))
        p = self.summary()['phase2']['planning']
        self.assertEqual(p['dependency_count'], 20)
        self.assertEqual(p['milestone_count'], 40)
        self.assertEqual(p['milestone_verified_count'], 0)
        self.assertEqual(p['blocked_reasons']['manual'], 5)

    def test_metadata_allowlists_and_count_bounds(self):
        self.write('agenda.json', {'metadata': {
            'relationships': {'status': 'OBSERVED', 'categories': {'cooperation': 5, 'PRIVATE': 'PRIVATE'}},
            'admission': {'status': 'queued', 'waiting_count': 10**80, 'active_count': True, 'private': 'PRIVATE'},
            'stage1_evaluation': {'status': 'evaluated', 'sample_count': 12, 'private': 'PRIVATE'}}})
        self.write('agency-status.json', summarize_phase2_agenda(json.loads((self.mind / 'agenda.json').read_text())))
        p = self.summary()['phase2']
        self.assertNotIn('PRIVATE', json.dumps(p))
        self.assertEqual(p['admission']['waiting_count'], 1024)
        self.assertEqual(p['admission']['active_count'], 0)
        self.assertEqual(p['evaluation']['stage'], 'Stage1')
        self.assertEqual(p['evaluation']['action_selection'], 'unchanged')
