"""Copilot partner review: legacy goals share the one bounded agenda scheduler."""
from __future__ import annotations

import importlib.util
import unittest
from unittest.mock import patch

from noema_orin.agenda import AgendaManager, AgendaStep
from noema_orin.project_planner import project_goal, proposal_matches_goal

SDK = importlib.util.find_spec('noema_client') is not None


def legacy_goal():
    return AgendaStep('CRAFT_FOR_FLEET', 'fixture.room', 'fixture.bench',
                      created_seq=10, expires_seq=100, priority=1,
                      resource_requirements={'energy': 1})


class LegacyGoalSelectionTests(unittest.TestCase):
    def test_selected_legacy_goal_is_not_silently_hidden(self):
        legacy = legacy_goal()
        project = AgendaStep('REPAIR_INFRA', 'fixture.room', 'fixture.relay',
                             created_seq=10, expires_seq=100, priority=0.1,
                             project={'project_id': 'fixture.project'})
        manager = AgendaManager(steps=[legacy, project])
        self.assertIs(project_goal(manager, 11, {'energy': 20}), legacy,
                      'higher-ranked legacy work must remain executable, not become None')
        self.assertEqual(project.status, 'pending')

    def test_legacy_proposal_still_requires_exact_offered_action_and_target(self):
        step = legacy_goal()
        manager = AgendaManager(steps=[step])
        manager.active_step(11, observed_budgets={'energy': 20})
        proposal = {'action': 'CRAFT', 'target_id': 'fixture.bench'}
        offered = [{'action': 'CRAFT', 'target_id': 'fixture.bench', 'available': True}]
        self.assertTrue(proposal_matches_goal(step, proposal, offered))
        for invalid in ([], [{'action': 'CRAFT', 'target_id': None}],
                        [{'action': 'CRAFT', 'target_id': 'fixture.bench', 'available': False}],
                        [{'action': 'CRAFT', 'target_id': 'fixture.bench', 'raw': {'available': False}}]):
            with self.subTest(offered=invalid):
                self.assertFalse(proposal_matches_goal(step, proposal, invalid))
        self.assertFalse(proposal_matches_goal(step, {'action': 'CRAFT', 'target_id': 'other'}, offered))
        self.assertFalse(proposal_matches_goal(step, {'action': 'REPAIR', 'target_id': 'fixture.bench'}, offered))
        step.goal_kind = 'UNKNOWN_LOCAL_KIND'
        self.assertFalse(proposal_matches_goal(step, proposal, offered))

    def test_legacy_dependencies_and_observed_budget_still_control_selection(self):
        step = legacy_goal()
        manager = AgendaManager(steps=[step])
        self.assertIsNone(project_goal(manager, 11, {}))
        self.assertEqual(step.blocked_reason, 'resource_unknown')
        self.assertIsNone(project_goal(manager, 12, {'energy': 0}))
        self.assertEqual(step.blocked_reason, 'resource_shortage')
        self.assertIs(project_goal(manager, 13, {'energy': 1}), step)
        step.depends_on = ['missing.prerequisite']
        self.assertIsNone(project_goal(manager, 14, {'energy': 1}))


@unittest.skipUnless(SDK, 'official noema-client integration profile')
class LegacyGoalRuntimeTests(unittest.TestCase):
    def setUp(self):
        import test_phase2_behavior as fixtures
        self.fixture = fixtures.Phase2BehaviorTests('test_quiet_three_decisions_never_infer_or_wander')
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.adapter = self.fixture.adapter
        self.fixture.decide(self.fixture.observation(condition=100))
        self.goal = legacy_goal()
        self.adapter.agenda_manager.steps = [self.goal]
        self.adapter.agenda_manager.last_refresh_turn = sum(self.adapter.stats.values())
        self.observation = self.fixture.observation(seq=11, condition=100)
        self.observation['cycle'] = 2
        self.observation['affordances'].append({'action': 'CRAFT', 'target_id': 'fixture.bench',
                                               'available': True, 'requires': {'energy': 1}})

    def propose(self, target='fixture.bench'):
        from noema_client.types import ActionProposal
        from noema_orin.playbooks import PlaybookResult
        result = PlaybookResult('CRAFT_FOR_FLEET', ActionProposal(action='CRAFT', target_id=target,
                                                                 arguments={'recipe_id': 'fixture.recipe'}))
        with patch('noema_orin.playbooks.run_role_playbook', return_value=result):
            return self.fixture.decide(self.observation)

    def test_legacy_goal_executes_one_grounded_play_without_becoming_completed(self):
        action = self.propose()
        self.assertIsNotNone(action)
        self.assertEqual((action.action, action.target_id), ('CRAFT', 'fixture.bench'))
        self.assertEqual(self.adapter.last_playbook_state, 'AGENDA_WORK:CRAFT_FOR_FLEET')
        self.assertEqual(self.goal.project, {})
        self.assertNotEqual(self.goal.status, 'done')
        self.assertEqual(self.goal.evidence, {})
        restored = AgendaManager.from_disk(self.adapter.mind_dir)
        matching = [step for step in restored.steps if step.step_id == self.goal.step_id]
        self.assertEqual(len(matching), 1)
        self.assertNotEqual(matching[0].status, 'done')
        self.fixture.assert_preserved()

    def test_unrelated_play_and_withdrawn_affordance_still_abstain(self):
        action = self.propose('fixture.other')
        self.assertTrue(action is None or action.action == 'WAIT')
        self.observation['sequence'] = 12
        self.observation['affordances'] = [offer for offer in self.observation['affordances']
                                           if offer['action'] != 'CRAFT']
        action = self.propose()
        self.assertTrue(action is None or action.action == 'WAIT')
        self.assertNotEqual(self.goal.status, 'done')


if __name__ == '__main__':
    unittest.main()
