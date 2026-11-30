"""Fail-closed Phase II adapter regressions, using real scoped approved fixtures."""
from __future__ import annotations
import contextlib
import io
import threading
import unittest
from unittest.mock import patch

import test_phase2_behavior as fixtures


@unittest.skipUnless(fixtures.SDK, 'official noema-client integration profile')
class Phase2SafetyTests(unittest.TestCase):
    def setUp(self):
        fixtures.Phase2BehaviorTests.setUp(self)
        self.adapter.stop = threading.Event()

    observation = fixtures.Phase2BehaviorTests.observation
    assert_preserved = fixtures.Phase2BehaviorTests.assert_preserved

    def run_decide(self, observation):
        with contextlib.redirect_stdout(io.StringIO()):
            return self.adapter.decide({'canonical': observation})

    def test_repeated_current_repair_never_uses_activity_loop_breaker(self):
        from noema_client.types import ActionProposal
        proposal = ActionProposal(action='REPAIR', target_id='fixture.relay')
        with patch.object(self.adapter, '_loop_break_move', return_value=ActionProposal(action='MOVE', target_id='east')) as wander, \
             patch.object(self.adapter, '_chat', side_effect=AssertionError('no model')) as chat:
            for seq in (10, 11, 12, 13):
                observation = self.observation(seq)
                observation['cycle'] = seq
                self.adapter.recent = [{'action': 'REPAIR', 'target': 'fixture.relay'}] * 3
                # Exercise decide's activity gate independently of project selection.
                with patch.object(self.adapter, '_plan', return_value=proposal):
                    action = self.run_decide(observation)
                self.assertIsNotNone(action)
                self.assertEqual((action.action, action.target_id), ('REPAIR', 'fixture.relay'))
            wander.assert_not_called()
            chat.assert_not_called()
        self.assert_preserved()

    def test_real_project_repair_remains_legal_with_repeated_activity_history(self):
        from noema_client.types import ActionProposal
        with patch.object(self.adapter, '_loop_break_move', return_value=ActionProposal(action='MOVE', target_id='east')) as wander, \
             patch.object(self.adapter, '_chat', side_effect=AssertionError('no model')) as chat:
            for seq in (10, 11, 12):
                observation = self.observation(seq)
                observation['cycle'] = seq
                self.adapter.recent = [{'action': 'REPAIR', 'target': 'fixture.relay'}] * 3
                action = self.run_decide(observation)
                self.assertIsNotNone(action)
                self.assertEqual((action.action, action.target_id), ('REPAIR', 'fixture.relay'))
            wander.assert_not_called()
            chat.assert_not_called()
        self.assert_preserved()

    def test_missing_and_regressing_sequence_preserve_report_journal_affinity(self):
        from noema_client.types import ActionProposal
        with patch.object(self.adapter, '_plan', return_value=ActionProposal(action='WAIT')):
            self.assertIsNotNone(self.run_decide(self.observation(10)))
        journal = self.adapter.outcome_journal
        memory = self.adapter.memory
        scope = self.adapter.persistence_scope
        mind = self.adapter.mind_dir
        for mode in ('missing', 'regression', 'boolean'):
            with self.subTest(mode=mode):
                observation = self.observation(9)
                if mode == 'missing':
                    observation.pop('sequence')
                elif mode == 'boolean':
                    observation['sequence'] = True
                with patch.object(self.adapter, '_plan', side_effect=AssertionError('must not plan')) as plan, \
                     patch.object(self.adapter, '_chat', side_effect=AssertionError('must not infer')) as chat:
                    self.assertIsNone(self.run_decide(observation))
                plan.assert_not_called()
                chat.assert_not_called()
                self.assertIs(self.adapter.outcome_journal, journal)
                self.assertIs(self.adapter.memory, memory)
                self.assertEqual(self.adapter.persistence_scope, scope)
                self.assertEqual(self.adapter.mind_dir, mind)
        self.assert_preserved()

    def test_stop_before_decide_precedes_any_store_binding_or_planning(self):
        self.adapter.stop.set()
        with patch.object(self.adapter, '_bind_phase2', side_effect=AssertionError('no store binding after stop')) as bind, \
             patch.object(self.adapter, '_plan', side_effect=AssertionError('no plan after stop')) as plan, \
             patch.object(self.adapter, '_chat', side_effect=AssertionError('no model after stop')) as chat:
            self.assertIsNone(self.run_decide(self.observation()))
        bind.assert_not_called()
        plan.assert_not_called()
        chat.assert_not_called()
        self.assertIsNone(self.adapter.memory)
        self.assert_preserved()

    def test_stop_after_binding_preserves_report_without_reading_memory(self):
        self.assertIsNotNone(self.run_decide(self.observation()))
        journal, memory = self.adapter.outcome_journal, self.adapter.memory
        self.adapter.stop.set()
        with patch.object(memory, 'recall', side_effect=AssertionError('no memory read after stop')) as recall, \
             patch.object(self.adapter, '_plan', side_effect=AssertionError('no planning after stop')) as plan, \
             patch.object(self.adapter, '_menu', side_effect=AssertionError('no menu after stop')) as menu:
            self.assertIsNone(self.run_decide(self.observation(11)))
        recall.assert_not_called()
        plan.assert_not_called()
        menu.assert_not_called()
        self.assertIs(self.adapter.outcome_journal, journal)
        self.assertIs(self.adapter.memory, memory)
        self.assert_preserved()

    def test_plan_none_is_safe_abstention_not_fallback(self):
        with patch.object(self.adapter, '_plan', return_value=None), \
             patch.object(self.adapter, '_chat', side_effect=AssertionError('no model fallback')) as chat, \
             patch.object(self.adapter, '_role_fallback', side_effect=AssertionError('no role fallback')) as fallback, \
             patch.object(self.adapter, '_loop_break_move', side_effect=AssertionError('no wandering')) as wander:
            action = self.run_decide(self.observation())
        self.assertTrue(action is None or action.action == 'WAIT')
        chat.assert_not_called()
        fallback.assert_not_called()
        wander.assert_not_called()
        self.assert_preserved()

    def test_pulse_write_failure_never_falls_through_to_inference_or_wandering(self):
        with patch.object(self.adapter, '_publish_phase2_status', return_value=False) as publish, \
             patch.object(self.adapter, '_chat', side_effect=AssertionError('no model fallback')) as chat, \
             patch.object(self.adapter, '_role_fallback', side_effect=AssertionError('no role fallback')) as fallback, \
             patch.object(self.adapter, '_loop_break_move', side_effect=AssertionError('no wandering')) as wander:
            action = self.run_decide(self.observation())
        self.assertTrue(action is None or action.action == 'WAIT')
        publish.assert_called()
        chat.assert_not_called()
        fallback.assert_not_called()
        wander.assert_not_called()
        self.assert_preserved()

    def test_withdrawn_current_affordance_cannot_execute_persisted_project(self):
        first = self.run_decide(self.observation(10))
        self.assertEqual((first.action, first.target_id), ('REPAIR', 'fixture.relay'))
        manager = self.adapter.agenda_manager
        original = next(s for s in manager.steps if s.project.get('role') == 'custodian')
        observation = self.observation(11)
        observation['affordances'] = [{'action': 'WAIT', 'available': True}]
        with patch.object(self.adapter, '_chat', side_effect=AssertionError('no model fallback')) as chat, \
             patch.object(self.adapter, '_role_fallback', side_effect=AssertionError('no role fallback')) as fallback, \
             patch.object(self.adapter, '_loop_break_move', side_effect=AssertionError('no wandering')) as wander:
            action = self.run_decide(observation)
        self.assertTrue(action is None or action.action == 'WAIT')
        self.assertNotEqual(original.status, 'done')
        chat.assert_not_called()
        fallback.assert_not_called()
        wander.assert_not_called()
        self.assert_preserved()
