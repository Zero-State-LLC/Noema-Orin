"""Actual adapter Phase II project behavior. Synthetic observations, no live calls."""
from __future__ import annotations
import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SDK = importlib.util.find_spec('noema_client') is not None


@unittest.skipUnless(SDK, 'official noema-client integration profile')
class Phase2BehaviorTests(unittest.TestCase):
    def setUp(self):
        from noema_orin.orin_adapter import OrinAdapter
        from noema_orin.roles import role_for
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.mind = self.root / 'm03' / 'mind'
        self.mind.mkdir(parents=True)
        self.legacy = self.mind / 'agenda.json'
        self.legacy.write_text('{"private":"LEGACY_PRIVATE_SENTINEL"}')
        self.legacy_bytes = self.legacy.read_bytes()
        self.charter = self.mind / 'charter.json'
        self.charter.write_text(json.dumps(dict(schema_version=1, charter_version=1, enabled=True,
            role='custodian', player_id='fixture.player', world_id='fixture.world', genesis_id='fixture.genesis')))
        self.charter_bytes = self.charter.read_bytes()
        self.adapter = OrinAdapter(base_url='http://127.0.0.1:1', model='fixture', brief='private fixture brief')
        self.adapter.health.role = 'Rivet-custodian'
        spec = role_for('custodian')
        self.adapter.allowed = frozenset(spec['allow'])
        self.adapter.verbs = set(spec['verbs'])
        self.adapter.configure_phase2(root=self.root, mind=self.mind, controller_id='m03', profile='hosted', protocol='1')
        self.addCleanup(self.adapter._detach_phase2)

    def observation(self, seq=10, condition=20):
        return {'self': 'fixture.player', 'world_id': 'fixture.world', 'genesis_id': 'fixture.genesis',
            'sequence': seq, 'cycle': 1,
            'location': {'room_id': 'fixture.room', 'name': 'Fixture Exchange', 'exits': [],
                'entities': [{'entity_id': 'fixture.relay', 'entity_type': 'INFRASTRUCTURE',
                              'infra_type': 'relay', 'condition': condition}]},
            'resources': {'energy': 20, 'attention': 20, 'compute': 20, 'storage': 10},
            'organizations': [], 'open_contracts': [], 'scars': [], 'inventory': [],
            'affordances': [{'action': 'WAIT', 'available': True},
                {'action': 'REPAIR', 'target_id': 'fixture.relay', 'available': True,
                 'requires': {'energy': 1, 'compute': 1}}]}

    def decide(self, observation):
        with patch.object(self.adapter, '_chat', side_effect=AssertionError('no inference')) as chat, \
             patch.object(self.adapter, '_loop_break_move', side_effect=AssertionError('no wandering')) as wander, \
             contextlib.redirect_stdout(io.StringIO()):
            proposal = self.adapter.decide({'canonical': observation})
        chat.assert_not_called()
        wander.assert_not_called()
        return proposal

    def pulse(self):
        path = self.mind / 'agency-status.json'
        self.assertTrue(path.is_file(), 'runtime must publish sanitized current-scope pulse')
        value = json.loads(path.read_text())
        from noema_orin.dashboard.agency import project_phase2
        self.assertEqual(value, project_phase2(value), 'producer must emit the allowlisted aggregate schema only')
        self.assertEqual(value['label'], 'TELEMETRY')
        self.assertEqual(value['evaluation']['action_selection'], 'unchanged')
        encoded = json.dumps(value)
        for private in ('fixture.player', 'fixture.world', 'fixture.genesis', 'fixture.relay',
                        'fixture.room', 'LEGACY_PRIVATE_SENTINEL', 'private fixture brief'):
            self.assertNotIn(private, encoded)
        return value

    def assert_preserved(self):
        self.assertEqual(self.legacy.read_bytes(), self.legacy_bytes)
        self.assertEqual(self.charter.read_bytes(), self.charter_bytes)
        self.assertEqual(self.adapter.health.role, 'Rivet-custodian')

    def test_custodian_repairs_actual_project_target_without_proposal_completion(self):
        action = self.decide(self.observation())
        self.assertIsNotNone(action)
        self.assertEqual((action.action, action.target_id), ('REPAIR', 'fixture.relay'))
        manager = self.adapter.agenda_manager
        goals = [s for s in manager.steps if s.project.get('role') == 'custodian']
        self.assertEqual(len(goals), 1, 'actual projected role goal must be installed')
        self.assertNotEqual(goals[0].status, 'done', 'proposal is not accepted benefit')
        self.assertEqual(goals[0].milestones['work'], 'pending')
        self.assertGreaterEqual(self.pulse()['planning']['project_count'], 1)
        self.assert_preserved()

    def test_unrelated_role_playbook_result_cannot_escape_active_project(self):
        from noema_client.types import ActionProposal
        from noema_orin.playbooks import PlaybookResult
        unrelated = PlaybookResult('fixture_unrelated', ActionProposal(action='REPAIR', target_id='fixture.unrelated'))
        with patch('noema_orin.playbooks.run_role_playbook', return_value=unrelated):
            action = self.decide(self.observation())
        self.assertTrue(action is None or action.action == 'WAIT', 'must reject unrelated proposal rather than infer or wander')
        self.assert_preserved()

    def test_quiet_three_decisions_never_infer_or_wander(self):
        for seq in (10, 11, 12):
            observation = self.observation(seq, condition=100)
            action = self.decide(observation)
            self.assertTrue(action is None or action.action == 'WAIT')
        self.assertEqual(self.pulse()['planning']['project_count'], 0)
        self.assert_preserved()

    def test_missing_budget_or_current_offer_never_executes_project(self):
        for mode in ('budget', 'offer'):
            with self.subTest(mode=mode):
                observation = self.observation()
                if mode == 'budget':
                    observation['affordances'][1].pop('requires')
                else:
                    observation['affordances'] = observation['affordances'][:1]
                action = self.decide(observation)
                self.assertTrue(action is None or action.action == 'WAIT')
        self.assert_preserved()

    def test_genesis_loss_clears_current_pulse_and_submits_nothing(self):
        self.decide(self.observation())
        self.assertGreaterEqual(self.pulse()['planning']['project_count'], 1)
        missing = self.observation(11)
        del missing['genesis_id']
        self.assertIsNone(self.decide(missing))
        pulse = self.pulse()
        self.assertEqual(pulse['planning']['status'], 'NOT_COMPUTABLE')
        self.assertEqual(pulse['planning']['project_count'], 0)
        self.assert_preserved()

    def test_unsupported_office_review_stays_assessment_only(self):
        from noema_orin.roles import role_for
        self.charter.write_text(json.dumps(dict(schema_version=1, charter_version=1, enabled=True,
            role='founder', player_id='fixture.player', world_id='fixture.world', genesis_id='fixture.genesis')))
        self.charter_bytes = self.charter.read_bytes()
        self.adapter.health.role = 'Aphelia-founder'
        spec = role_for('founder')
        self.adapter.allowed = frozenset(spec['allow'])
        self.adapter.verbs = set(spec['verbs'])
        observation = self.observation(condition=100)
        observation['organizations'] = [{'org_id': 'fixture.org', 'my_role': 'founder',
            'offices': [{'office_id': 'fixture.office', 'status': 'VACANT'}]}]
        observation['affordances'].append({'action': 'INSPECT', 'target_id': 'fixture.office',
                                          'available': True, 'requires': {'energy': 1}})
        action = self.decide(observation)
        self.assertTrue(action is None or action.action == 'WAIT')
        self.assertFalse(any(s.project and s.goal_kind for s in self.adapter.agenda_manager.steps),
                         'unsupported office review must not become an executable goal')
        self.assertEqual(self.legacy.read_bytes(), self.legacy_bytes)
        self.assertEqual(self.charter.read_bytes(), self.charter_bytes)

    def test_project_identity_and_original_ttl_survive_reload_and_refresh(self):
        from noema_orin.agenda import AgendaManager
        self.decide(self.observation())
        manager = self.adapter.agenda_manager
        goal = next(s for s in manager.steps if s.project.get('role') == 'custodian')
        original = (goal.step_id, goal.created_seq, goal.expires_seq)
        manager.save(self.adapter.mind_dir)
        self.adapter.agenda_manager = AgendaManager.from_disk(self.adapter.mind_dir)
        self.decide(self.observation(20))
        goals = [s for s in self.adapter.agenda_manager.steps if s.project.get('role') == 'custodian']
        self.assertEqual(len(goals), 1)
        self.assertEqual((goals[0].step_id, goals[0].created_seq, goals[0].expires_seq), original)
        self.assertNotEqual(goals[0].status, 'done')
        self.assert_preserved()

    def test_rejection_or_no_observed_benefit_cannot_complete_project(self):
        from noema_client.types import CommandResult, PlayReport, TurnResult
        action = self.decide(self.observation())
        goal = next(s for s in self.adapter.agenda_manager.steps if s.project.get('role') == 'custodian')
        for ok, condition in ((False, 50), (True, 20)):
            with self.subTest(ok=ok):
                self.adapter.outcome_journal.begin_session()
                self.adapter.outcome_journal.note(self.observation(), action, metadata={'goal_id': goal.step_id})
                result = PlayReport([TurnResult(ok=ok, proposal=action, result=CommandResult(ok=ok,
                    observation=self.observation(11, condition), error=None, settled=True, http_status=200,
                    failure=None, idempotency_key='fixture.key', request_id='fixture.request'))])
                self.adapter.outcome_journal.reconcile(result, self.adapter.memory, self.adapter.agenda_manager)
                self.assertNotEqual(goal.status, 'done')
                self.assertNotEqual(goal.milestones['work'], 'observed')
        self.assert_preserved()

    def test_genesis_change_clears_pulse_without_rebinding_report_owner(self):
        self.decide(self.observation())
        old_scope = self.adapter.persistence_scope
        observation = self.observation(11)
        observation['genesis_id'] = 'fixture.othergenesis'
        self.assertIsNone(self.decide(observation))
        self.assertEqual(self.adapter.persistence_scope, old_scope)
        self.assertEqual(self.pulse()['planning']['status'], 'NOT_COMPUTABLE')
        self.assert_preserved()

    def test_only_accepted_actual_benefit_completes_original_goal(self):
        from noema_client.types import CommandResult, PlayReport, TurnResult
        action = self.decide(self.observation())
        self.assertIsNotNone(action)
        goals = [s for s in self.adapter.agenda_manager.steps if s.project.get('role') == 'custodian']
        self.assertEqual(len(goals), 1)
        goal = goals[0]
        stable_id, ttl = goal.step_id, goal.expires_seq
        after = self.observation(11, condition=50)
        def report(ok, observation):
            return PlayReport([TurnResult(ok=ok, proposal=action, result=CommandResult(ok=ok,
                observation=observation, error=None, settled=True, http_status=200,
                failure=None, idempotency_key='fixture.key', request_id='fixture.request'))])
        journal = self.adapter.outcome_journal
        self.assertNotEqual(goal.status, 'done')
        journal.reconcile(None, self.adapter.memory, self.adapter.agenda_manager)
        self.assertNotEqual(goal.status, 'done')
        accepted = report(True, after)
        self.assertEqual(journal.reconcile(accepted, self.adapter.memory, self.adapter.agenda_manager)['accepted'], 1)
        self.assertEqual(goal.status, 'done')
        self.assertEqual((goal.step_id, goal.expires_seq), (stable_id, ttl))
        snapshot = copy.deepcopy(goal.to_dict())
        self.assertEqual(journal.reconcile(accepted, self.adapter.memory, self.adapter.agenda_manager)['duplicate'], 1)
        self.assertEqual(goal.to_dict(), snapshot)
        self.assert_preserved()
