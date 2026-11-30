"""Receipt-bound goal retention regressions against the real agenda and journal."""
import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from noema_orin.agenda import AgendaManager, AgendaStep
from noema_orin.outcome_memory import OutcomeJournal


def observation(sequence, condition=20, world="world.test"):
    return {"sequence": sequence, "self": "player.test", "world": world,
            "world_id": world, "genesis_id": "genesis.test",
            "location": {"room_id": "room.work", "entities": [
                {"entity_id": "infra.a", "condition": condition},
                {"entity_id": "infra.b", "condition": condition}]}}


def work_map():
    return SimpleNamespace(shared_work=lambda *args, **kwargs: [
        {"room_id": "room.work", "target_id": "infra.a", "condition": 10},
        {"room_id": "room.work", "target_id": "infra.b", "condition": 20}])


def refresh(manager, sequence):
    return manager.refresh(role="custodian", canonical=observation(sequence),
                           world_map=work_map(), traits={}, current_seq=sequence)


def proposal():
    return SimpleNamespace(action="REPAIR", target_id="infra.b", arguments={})


def receipt(action, after, *, accepted=True, settled=True):
    return SimpleNamespace(proposal=action, ok=accepted,
                           failure=None if accepted else "ACTION_REJECTED",
                           result=SimpleNamespace(settled=settled, observation={"canonical": after},
                                                  error=None if accepted else {"code": "REFUSED"}, raw={}))


class ReceiptRetentionTests(unittest.TestCase):
    def retain(self, manager, step):
        retain = getattr(manager, "retain_for_receipt", None)
        self.assertTrue(callable(retain), "agenda needs bounded receipt-bound retention outside five slots")
        retain(step.step_id)

    def scenario(self, mind):
        manager = AgendaManager()
        manager.bind(observation(1))
        refresh(manager, 1)
        refresh(manager, 50)
        second = next(step for step in manager.steps
                      if step.target_id == "infra.b" and step.created_seq == 50)
        journal = OutcomeJournal(mind)
        journal.begin_session()
        action = proposal()
        evidence = journal.note(observation(50), action, {"goal_id": second.step_id})
        self.assertIsNotNone(evidence)
        self.retain(manager, second)
        refresh(manager, 100)
        return manager, journal, action, second.step_id, evidence

    def test_second_repair_goal_survives_refresh_save_reload_and_delayed_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory)
            manager, journal, action, identity, evidence = self.scenario(mind)
            self.assertLessEqual(len(manager.steps), 5)
            self.assertIn(identity, [step.step_id for step in manager.receipt_steps])
            manager.save(mind)
            restored = AgendaManager.from_disk(mind)
            self.assertTrue(restored.bind(observation(100)))
            original = next(step for step in restored.receipt_steps if step.step_id == identity)
            self.assertEqual((original.created_seq, original.expires_seq), (50, 90))
            counts = journal.reconcile([receipt(action, observation(51, 60))], None, restored)
            self.assertEqual(counts["accepted"], 1)
            self.assertEqual((original.status, original.completed_seq), ("done", 51))
            self.assertEqual(original.evidence["evidence_id"], evidence)
            before = original.to_dict()
            duplicate = journal.reconcile([receipt(action, observation(51, 60))], None, restored)
            self.assertEqual(duplicate["duplicate"], 1)
            self.assertEqual(original.to_dict(), before)
            newer = next(step for step in restored.steps
                         if step.target_id == "infra.b" and step.created_seq == 100)
            restored.mark_progress(canonical=observation(101, 80), before=observation(100, 60),
                                   action="REPAIR", target_id="infra.b", current_seq=101,
                                   outcome={"ok": True}, evidence_id=evidence, step_id=newer.step_id)
            self.assertNotEqual(newer.status, "done", "one receipt cannot complete a newer goal too")
            restored.save(mind)
            again = AgendaManager.from_disk(mind)
            goal = next(step for step in again.receipt_steps if step.step_id == identity)
            self.assertEqual(goal.to_dict(), before)
            self.assertFalse(any(step.status == "done" for step in again.steps if step.created_seq == 100))

    def test_newest_terminal_history_is_not_list_tail(self):
        newest = AgendaStep("REPAIR_INFRA", "room.work", "infra.new", created_seq=90,
                            expires_seq=130, status="done", completed_seq=99)
        middle = AgendaStep("REPAIR_INFRA", "room.work", "infra.middle", created_seq=40,
                            expires_seq=80, status="blocked", last_attempt_seq=70)
        oldest = AgendaStep("REPAIR_INFRA", "room.work", "infra.old", created_seq=1,
                            expires_seq=41, status="blocked", last_attempt_seq=20)
        manager = AgendaManager(steps=[newest, middle, oldest])
        refresh(manager, 100)
        terminals = [step for step in manager.steps if step.status in ("done", "blocked")]
        self.assertIn(newest.step_id, [step.step_id for step in terminals])
        self.assertNotIn(oldest.step_id, [step.step_id for step in terminals])

    def test_unknown_rejection_and_cross_scope_never_complete_retained_goal(self):
        for verdict in ("unknown", "restart", "unsettled", "rejected", "other_world", "manager_rebound"):
            with self.subTest(verdict=verdict), tempfile.TemporaryDirectory() as directory:
                manager, journal, action, identity, _ = self.scenario(Path(directory))
                goal = next(step for step in manager.receipt_steps if step.step_id == identity)
                if verdict == "restart":
                    journal = OutcomeJournal(Path(directory))
                if verdict == "manager_rebound":
                    manager.bind(observation(100, world="world.other"))
                after = observation(51, 60, world="world.other" if verdict == "other_world" else "world.test")
                report = [] if verdict == "unknown" else [receipt(
                    action, after, accepted=verdict != "rejected", settled=verdict != "unsettled")]
                counts = journal.reconcile(report, None, manager)
                self.assertNotEqual(goal.status, "done")
                self.assertNotEqual(goal.evidence.get("label"), "OBSERVED")
                self.assertFalse(any(step.status == "done" for step in manager.steps))
                if verdict in ("unknown", "restart", "unsettled", "other_world"):
                    self.assertEqual(counts["unknown"], 1)
                if verdict == "rejected":
                    self.assertEqual(counts["rejected"], 1)

    def test_receipt_retention_is_bounded_and_coalesces_current_objects_on_reload(self):
        manager = AgendaManager()
        for sequence in range(1, 81):
            step = AgendaStep("REPAIR_INFRA", "room.work", f"infra.{sequence}",
                              created_seq=sequence, expires_seq=sequence + 40)
            manager.steps = [step]
            self.retain(manager, step)
            self.retain(manager, step)
        self.assertEqual(len(manager.receipt_steps), 64)
        self.assertEqual(len({step.step_id for step in manager.receipt_steps}), 64)
        self.assertEqual({step.created_seq for step in manager.receipt_steps}, set(range(17, 81)))
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory)
            manager.save(mind)
            restored = AgendaManager.from_disk(mind)
            self.assertEqual(len(restored.receipt_steps), 64)
            current = restored.steps[0]
            archived = next(step for step in restored.receipt_steps if step.step_id == current.step_id)
            self.assertIs(current, archived, "one goal identity must not become divergent current/history copies")


class AdapterReceiptRetentionTests(unittest.TestCase):
    def adapter(self, mind):
        try:
            from noema_client.types import ActionProposal
        except ImportError:
            self.skipTest("needs official noema_client")
        from noema_orin.orin_adapter import OrinAdapter

        adapter = OrinAdapter(base_url="http://127.0.0.1:1", model="fixture", brief="fixture")
        adapter.mind_dir = mind
        adapter.agenda_manager = AgendaManager()
        adapter.outcome_journal = OutcomeJournal(mind)
        adapter.outcome_journal.begin_session()
        return adapter, ActionProposal

    def decide(self, adapter, action_type, sequence, target):
        step = AgendaStep("REPAIR_INFRA", "room.work", target,
                          created_seq=sequence, expires_seq=sequence + 40)
        adapter.agenda_manager.steps = [step]
        action = action_type(action="REPAIR", target_id=target)
        with patch.object(adapter, "_menu", return_value=[]), \
                patch.object(adapter, "_plan", return_value=action), \
                contextlib.redirect_stdout(io.StringIO()):
            returned = adapter.decide({"canonical": observation(sequence)})
        self.assertIs(returned, action)
        return step

    def test_actual_decide_archives_original_goal_and_persists_without_explicit_save(self):
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory)
            adapter, action_type = self.adapter(mind)
            step = self.decide(adapter, action_type, 50, "infra.b")
            journal = adapter.outcome_journal
            manager = adapter.agenda_manager
            self.assertEqual(journal.rows[0]["goal_id"], step.step_id)
            self.assertIs(manager.receipt_steps[0], step)
            restored = AgendaManager.from_disk(mind)
            self.assertEqual(restored.receipt_steps[0].to_dict(), step.to_dict())
            self.assertIs(restored.receipt_steps[0], restored.steps[0])
            refresh(manager, 100)
            manager.save(mind)
            restored = AgendaManager.from_disk(mind)
            counts = journal.reconcile([receipt(action_type(action="REPAIR", target_id="infra.b"),
                                                observation(51, 60))], None, restored)
            self.assertEqual(counts["accepted"], 1)
            archived = next(goal for goal in restored.receipt_steps if goal.step_id == step.step_id)
            self.assertEqual((archived.status, archived.completed_seq), ("done", 51))

    def test_full_journal_does_not_archive_65th_goal_or_evict_prior_receipt_references(self):
        with tempfile.TemporaryDirectory() as directory:
            mind = Path(directory)
            adapter, action_type = self.adapter(mind)
            expected = []
            for sequence in range(1, 65):
                step = self.decide(adapter, action_type, sequence, f"infra.{sequence}")
                expected.append(step.step_id)
            journal = adapter.outcome_journal
            manager = adapter.agenda_manager
            self.assertEqual([row["goal_id"] for row in journal.rows], expected)
            self.assertEqual([goal.step_id for goal in manager.receipt_steps], expected)
            overflow = self.decide(adapter, action_type, 65, "infra.65")
            self.assertEqual(len(journal.rows), 64)
            self.assertEqual(journal.overflow, 1)
            self.assertEqual([row["goal_id"] for row in journal.rows], expected)
            self.assertEqual([goal.step_id for goal in manager.receipt_steps], expected)
            self.assertNotIn(overflow.step_id, [goal.step_id for goal in manager.receipt_steps])
            restored = AgendaManager.from_disk(mind)
            self.assertEqual([goal.step_id for goal in restored.receipt_steps], expected)
            durable_journal = OutcomeJournal(mind)
            self.assertEqual([row["goal_id"] for row in durable_journal.rows], expected)


if __name__ == "__main__":
    unittest.main()
