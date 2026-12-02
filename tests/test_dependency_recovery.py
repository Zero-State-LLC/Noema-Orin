import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from noema_orin.agenda import AgendaManager, AgendaStep, MAX_RECEIPT_STEPS
from noema_orin.outcome_memory import MAX_PROCESSED, OutcomeJournal


BINDING = {"world_id": "test-world", "genesis_id": "test-genesis"}


def observation(seq, condition=20, **changes):
    return {**BINDING, "sequence": seq, "self": "test-player",
            "location": {"room_id": "r", "entities": [{"entity_id": "a", "condition": condition}]},
            **changes}


def step(target, expiry, **kwargs):
    return AgendaStep("REPAIR_INFRA", "r", target, created_seq=1, expires_seq=expiry, **kwargs)


class DependencyRecoveryTests(unittest.TestCase):
    def scenario(self, *, dependent_expiry=200, chain=False):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.mind = Path(folder.name)
        self.parent = step("a", 100)
        self.child = step("b", dependent_expiry, depends_on=[self.parent.step_id],
                          resource_requirements={"energy": 4})
        steps = [self.parent, self.child]
        if chain:
            steps.append(step("c", 300, depends_on=[self.child.step_id]))
        self.agenda = AgendaManager(steps=steps, binding=BINDING)
        self.assertTrue(self.agenda.bind(observation(2)))
        self.journal = OutcomeJournal(self.mind)
        self.journal.begin_session()
        self.agenda.attach_dependency_receipts(self.journal.dependency_receipts)
        self.proposal = NS(action="REPAIR", arguments={}, target_id="a")
        self.journal.note(observation(2), self.proposal, metadata={"goal_id": self.parent.step_id})
        self.agenda.retain_for_receipt(self.parent.step_id)
        self.assertIsNone(self.agenda.active_step(101, observed_budgets={"energy": 8}))
        self.assertEqual(self.child.status, "suspended")

    def reload_agenda(self):
        self.agenda.save(self.mind)
        self.agenda = AgendaManager.from_disk(self.mind)
        self.assertTrue(self.agenda.bind(observation(101)))
        self.agenda.attach_dependency_receipts(self.journal.dependency_receipts)
        self.parent, self.child = self.agenda.steps[:2]

    def reconcile(self, after=None, *, ok=True, settled=True):
        report = [NS(proposal=self.proposal, ok=ok, failure=None, reason=None,
                     result=NS(observation=after, settled=settled, raw={}, error=None))]
        return self.journal.reconcile(report, None, self.agenda, observation_validator=lambda o:
                                      all(o.get(k) == v for k, v in BINDING.items()))

    def history(self):
        return self.child.dependency_recovery[self.parent.step_id]

    def test_same_session_reload_preserves_history_and_rechecks_current_eligibility(self):
        self.scenario(chain=True)
        self.reload_agenda()
        self.assertEqual(self.history()["state"], "waiting")
        self.assertEqual(self.reconcile(observation(3, 40))["accepted"], 1)
        saved = dict(self.history())
        self.assertEqual((saved["since"], saved["outcome_seq"], saved["resolved"], saved["state"]),
                         (101, 3, 101, "recovered"))
        self.assertEqual(self.reconcile(observation(3, 40))["duplicate"], 1)
        self.assertEqual(self.history(), saved)
        self.journal.begin_session()  # Recovery survives disposal of that finished report.
        self.reload_agenda()
        self.assertIsNone(self.agenda.active_step(102, observed_budgets={"energy": 1}))
        self.assertEqual(self.child.blocked_reason, "resource_shortage")
        self.assertIs(self.agenda.active_step(103, observed_budgets={"energy": 8}), self.child)
        self.assertEqual((self.child.expires_seq, self.agenda.steps[2].blocked_reason),
                         (200, "dependency_pending"))

    def test_recovery_does_not_clear_another_direct_prerequisite(self):
        self.scenario()
        other = step("other", 200, resource_requirements={"compute": 4})
        self.agenda.steps.append(other)
        self.child.depends_on.append(other.step_id)
        self.reconcile(observation(3, 40))
        self.assertEqual(self.history()["state"], "recovered")
        self.assertIsNone(self.agenda.active_step(102, observed_budgets={"energy": 8}))
        self.assertEqual(self.child.blocked_reason, "dependency_pending")

    def test_expiry_equality_later_or_missing_canonical_timing_cannot_recover(self):
        for after in (observation(100, 40), observation(101, 40), observation(None, 40)):
            with self.subTest(after=after):
                self.scenario()
                self.reconcile(after)
                self.assertIsNone(self.agenda.active_step(102, observed_budgets={"energy": 8}))
                self.assertEqual(self.history()["state"], "unavailable")

    def test_old_session_cannot_reattach_after_controller_restart(self):
        self.scenario()
        self.journal = OutcomeJournal(self.mind)
        self.reload_agenda()
        self.assertEqual(self.reconcile(observation(3, 40))["accepted"], 0)
        self.assertIsNone(self.agenda.active_step(102, observed_budgets={"energy": 8}))
        self.assertEqual(self.history()["state"], "unavailable")

    def test_rejection_and_discordant_receipt_do_not_unlock(self):
        self.scenario()
        self.assertEqual(self.reconcile(ok=False)["rejected"], 1)
        self.assertEqual(self.history()["state"], "rejected")
        self.assertIsNone(self.agenda.active_step(102, observed_budgets={"energy": 8}))
        self.scenario()
        self.reconcile(observation(3, 40))
        self.reconcile(observation(3, 20))  # Contradicts the same outcome observation.
        self.assertIsNone(self.agenda.active_step(102, observed_budgets={"energy": 8}))
        self.assertEqual(self.history()["state"], "disputed")

    def test_foreign_rejection_cannot_dispute_a_verified_recovery(self):
        self.scenario()
        self.reconcile(observation(3, 40))
        self.assertEqual(self.history()["state"], "recovered")
        result = self.reconcile(observation(3, genesis_id="foreign"), ok=False)
        self.assertEqual(result["mismatch"], 1)
        for incomplete in (None, "invalid"):
            self.reconcile(incomplete, ok=False)
            self.assertEqual(self.history()["state"], "recovered")
        self.assertEqual(self.history()["state"], "recovered")
        self.assertIs(self.agenda.active_step(102, observed_budgets={"energy": 8}), self.child)
        # The equivalent contradiction with validated original identity still disputes it.
        self.reconcile(observation(3), ok=False)
        self.assertEqual(self.history()["state"], "disputed")
        self.assertIsNone(self.agenda.active_step(103, observed_budgets={"energy": 8}))

    def test_dispute_survives_session_rotation_while_operator_has_suspended_goal(self):
        self.scenario()
        self.reconcile(observation(3, 40))
        self.assertEqual(self.history()["state"], "recovered")
        self.assertTrue(self.agenda.suspend(self.child.step_id, "operator"))
        self.reconcile(observation(3), ok=False)
        self.assertEqual(self.child.blocked_reason, "manual:operator")
        self.assertEqual(self.history()["state"], "disputed")
        self.journal.begin_session()
        self.reload_agenda()
        self.assertTrue(self.agenda.resume(self.child.step_id))
        self.assertIsNone(self.agenda.active_step(102, observed_budgets={"energy": 8}))
        self.assertEqual(self.child.blocked_reason, "dependency_failed")

    def test_scope_mismatch_unknown_and_manual_or_expired_dependents_fail_closed(self):
        self.scenario(dependent_expiry=104)
        self.assertEqual(self.reconcile(observation(3, 40, genesis_id="different"))["mismatch"], 1)
        self.assertEqual(self.history()["state"], "waiting")
        self.assertEqual(self.reconcile(observation(3, 40), settled=False)["unknown"], 1)
        self.assertEqual(self.history()["state"], "waiting")
        self.assertIsNone(self.agenda.active_step(104, observed_budgets={"energy": 8}))
        self.reconcile(observation(3, 40))
        self.assertEqual(self.history()["state"], "expired")
        self.assertIsNone(self.agenda.active_step(105, observed_budgets={"energy": 8}))
        self.scenario()
        self.assertTrue(self.agenda.suspend(self.child.step_id))
        self.reconcile(observation(3, 40))
        self.assertIsNone(self.agenda.active_step(102, observed_budgets={"energy": 8}))
        self.assertEqual(self.child.blocked_reason, "manual:operator")

    def test_expired_prereq_without_retained_attempt_fails_immediately_never_waits(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        mind = Path(folder.name)
        parent = step("a", 100)
        child = step("b", 200, depends_on=[parent.step_id], resource_requirements={"energy": 4})
        agenda = AgendaManager(steps=[parent, child], binding=BINDING)
        self.assertTrue(agenda.bind(observation(2)))
        journal = OutcomeJournal(mind)
        journal.begin_session()
        agenda.attach_dependency_receipts(journal.dependency_receipts)
        self.assertIsNone(agenda.active_step(101, observed_budgets={"energy": 8}))
        self.assertEqual(parent.blocked_reason, "expired")
        self.assertEqual(child.status, "blocked")
        self.assertEqual(child.blocked_reason, "dependency_failed")
        self.assertEqual(child.dependency_recovery, {})

    def test_retained_evidence_loss_while_waiting_terminates_as_unavailable(self):
        self.scenario()
        self.assertEqual(self.history()["state"], "waiting")
        # Simulate retention eviction of the prerequisite receipt step and journal row.
        self.agenda.receipt_steps.clear()
        self.journal.rows.clear()
        self.assertIsNone(self.agenda.active_step(102, observed_budgets={"energy": 8}))
        self.assertEqual(self.history()["state"], "unavailable")
        self.assertEqual(self.child.status, "blocked")
        self.assertEqual(self.child.blocked_reason, "dependency_failed")

    def test_different_sequence_direct_settled_contradiction_disputes_verified_recovery(self):
        self.scenario()
        self.assertEqual(self.reconcile(observation(3, 40))["accepted"], 1)
        self.assertEqual(self.history()["state"], "recovered")
        self.assertIs(self.agenda.active_step(102, observed_budgets={"energy": 8}), self.child)
        # Same attempt later reporting a different direct settled canonical sequence (e.g. post-expiry)
        # contradicts the verified pre-expiry proof and disputes recovery.
        self.reconcile(observation(101, 40))
        self.assertEqual(self.history()["state"], "disputed")
        self.assertIsNone(self.agenda.active_step(103, observed_budgets={"energy": 8}))
        self.assertEqual(self.child.status, "blocked")
        self.assertEqual(self.child.blocked_reason, "dependency_failed")

    def test_multi_attempt_keeps_rejected_and_unavailable_distinct(self):
        # Two retained attempts: one rejected + one unknown stays waiting; both rejected -> rejected.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        mind = Path(folder.name)
        parent = step("a", 100)
        child = step("b", 200, depends_on=[parent.step_id], resource_requirements={"energy": 4})
        agenda = AgendaManager(steps=[parent, child], binding=BINDING)
        self.assertTrue(agenda.bind(observation(2)))
        journal = OutcomeJournal(mind)
        journal.begin_session()
        agenda.attach_dependency_receipts(journal.dependency_receipts)
        p1 = NS(action="REPAIR", arguments={}, target_id="a")
        p2 = NS(action="REPAIR", arguments={}, target_id="a")
        journal.note(observation(2), p1, metadata={"goal_id": parent.step_id})
        journal.note(observation(4), p2, metadata={"goal_id": parent.step_id})
        agenda.retain_for_receipt(parent.step_id)
        self.assertIsNone(agenda.active_step(101, observed_budgets={"energy": 8}))
        self.assertEqual(child.dependency_recovery[parent.step_id]["state"], "waiting")
        self.assertEqual(len(child.dependency_recovery[parent.step_id]["attempts"]), 2)
        validator = lambda o: all(o.get(k) == v for k, v in BINDING.items())
        # First attempt rejected, second still unresolved -> remains waiting.
        r1_rej = NS(proposal=p1, ok=False, failure=None, reason=None,
                    result=NS(observation=observation(3, 20), settled=True, raw={}, error=None))
        r2_unk = NS(proposal=p2, ok=True, failure=None, reason=None,
                    result=NS(observation=None, settled=False, raw={}, error=None))
        journal.reconcile([r1_rej, r2_unk], None, agenda, observation_validator=validator)
        self.assertEqual(child.dependency_recovery[parent.step_id]["state"], "waiting")
        # Second attempt also rejected -> terminal state is specifically "rejected" (not "unavailable").
        r2_rej = NS(proposal=p2, ok=False, failure=None, reason=None,
                    result=NS(observation=observation(5, 20), settled=True, raw={}, error=None))
        journal.reconcile([r1_rej, r2_rej], None, agenda, observation_validator=validator)
        self.assertEqual(child.dependency_recovery[parent.step_id]["state"], "rejected")
        self.assertIsNone(agenda.active_step(102, observed_budgets={"energy": 8}))
        self.assertEqual(child.blocked_reason, "dependency_failed")

        # Contrast: one rejected + one accepted without canonical benefit -> "unavailable" (distinct from "rejected").
        parent2 = step("a", 100)
        child2 = step("b", 200, depends_on=[parent2.step_id], resource_requirements={"energy": 4})
        agenda2 = AgendaManager(steps=[parent2, child2], binding=BINDING)
        self.assertTrue(agenda2.bind(observation(2)))
        journal2 = OutcomeJournal(Path(tempfile.mkdtemp(dir=mind)))
        journal2.begin_session()
        agenda2.attach_dependency_receipts(journal2.dependency_receipts)
        journal2.note(observation(2), p1, metadata={"goal_id": parent2.step_id})
        journal2.note(observation(4), p2, metadata={"goal_id": parent2.step_id})
        agenda2.retain_for_receipt(parent2.step_id)
        self.assertIsNone(agenda2.active_step(101, observed_budgets={"energy": 8}))
        r2_no_delta = NS(proposal=p2, ok=True, failure=None, reason=None,
                         result=NS(observation=observation(5, 20), settled=True, raw={}, error=None))
        journal2.reconcile([r1_rej, r2_no_delta], None, agenda2, observation_validator=validator)
        self.assertEqual(child2.dependency_recovery[parent2.step_id]["state"], "unavailable")
        self.assertIsNone(agenda2.active_step(102, observed_budgets={"energy": 8}))
        self.assertEqual(child2.blocked_reason, "dependency_failed")

    def test_duplicate_replay_cannot_unlock_rejected_or_unrelated_dependent(self):
        self.scenario()
        self.assertEqual(self.reconcile(ok=False)["rejected"], 1)
        self.assertEqual(self.history()["state"], "rejected")
        # Replaying the same attempt claiming ok=True with beneficial observation never unlocks.
        replay = self.reconcile(observation(3, 40), ok=True)
        self.assertEqual(replay["duplicate"], 1)
        self.assertEqual(replay["accepted"], 0)
        self.assertEqual(self.history()["state"], "rejected")
        self.assertIsNone(self.agenda.active_step(102, observed_budgets={"energy": 8}))
        self.assertEqual(self.child.blocked_reason, "dependency_failed")

    def test_chain_dependent_expiry_blocks_grandchild_even_if_root_receipt_arrives_later(self):
        self.scenario(dependent_expiry=150, chain=True)
        grandchild = self.agenda.steps[2]
        # At seq 101, parent expired (waiting), child suspended, grandchild also suspended (not prematurely failed).
        self.assertEqual(self.child.status, "suspended")
        self.assertEqual(grandchild.status, "suspended")
        # At seq 150, child itself expires while still waiting on parent -> child expired, grandchild blocked.
        self.assertIsNone(self.agenda.active_step(150, observed_budgets={"energy": 8}))
        self.assertEqual(self.history()["state"], "expired")
        self.assertEqual(self.child.blocked_reason, "expired")
        self.assertEqual(grandchild.status, "blocked")
        self.assertEqual(grandchild.blocked_reason, "dependency_failed")
        # Root receipt arriving after child expired must not revive either child or grandchild.
        self.reconcile(observation(3, 40))
        self.assertEqual(self.history()["state"], "expired")
        self.assertIsNone(self.agenda.active_step(151, observed_budgets={"energy": 8}))
        self.assertEqual(self.child.blocked_reason, "expired")
        self.assertEqual(grandchild.blocked_reason, "dependency_failed")

    def test_scope_mismatch_rejects_world_and_player_conflicts_and_preserves_bounds(self):
        # Verify dedup and retention bounds were not widened.
        self.assertEqual(MAX_PROCESSED, 256)
        self.assertEqual(MAX_RECEIPT_STEPS, 64)
        for conflict in ({"world_id": "other-world"}, {"genesis_id": "other-genesis"}, {"self": "other-player"}):
            with self.subTest(conflict=conflict):
                self.scenario()
                result = self.reconcile(observation(3, 40, **conflict))
                self.assertEqual(result["mismatch"], 1)
                self.assertEqual(result["accepted"], 0)
                self.assertEqual(self.history()["state"], "waiting")
                self.assertIsNone(self.agenda.active_step(102, observed_budgets={"energy": 8}))
