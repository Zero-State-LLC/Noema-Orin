import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from noema_orin.agenda import AgendaManager, AgendaStep
from noema_orin.outcome_memory import OutcomeJournal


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
