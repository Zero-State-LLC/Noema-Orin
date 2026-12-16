import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from noema_orin.memory import Memory
from noema_orin.memory_evidence import EvidenceStore
from noema_orin.scope import PersistenceScope
from noema_orin.agenda import AgendaManager, AgendaStep
from noema_orin.outcome_memory import OutcomeJournal


class EvidenceRetrievalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.scope = PersistenceScope(
            world_id="world.test", genesis_id="genesis.test", profile="offline",
            protocol="test-v1", controller_id="controller.test", player_id="player.test",
        )
        self.memory = Memory.scoped(self.root / "mind", scope=self.scope)
        self.store = EvidenceStore(self.memory)

    def tearDown(self):
        self.memory.close()
        self.tmp.cleanup()

    def record(self, name, sequence):
        return self.store.record(
            record_id=name, kind="observed_event", source_id=f"source:{name}",
            payload={"text": name}, sequence=sequence, confidence=1.0,
            confidence_basis="test-observation",
        )

    def observation(self, sequence):
        return {"world_id": self.scope.world_id, "genesis_id": self.scope.genesis_id,
                "self": self.scope.player_id, "sequence": sequence}

    def validator(self, observation):
        return PersistenceScope.from_canonical(
            observation, profile=self.scope.profile, protocol=self.scope.protocol,
            controller_id=self.scope.controller_id, expected=self.scope,
        )

    def query(self, sequence, **kwargs):
        return self.store.retrieve(expected_scope=self.scope,
                                   observation=self.observation(sequence),
                                   validator=self.validator, **kwargs)

    def test_historical_retrieval_applies_transition_cutoff(self):
        self.record("evidence.a", 10)
        self.store.transition(transition_id="transition.c", record_id="evidence.a",
                              kind="contradicted", source_id="source:c", sequence=30,
                              payload={"reason": "new evidence"})
        self.store.transition(transition_id="transition.i", record_id="evidence.a",
                              kind="invalidated", source_id="source:i", sequence=40,
                              payload={"reason": "expired"})
        self.assertEqual(len(self.query(29)), 1)
        at_contradiction = self.query(30)
        self.assertEqual(len(at_contradiction), 1)
        self.assertTrue(at_contradiction[0]["contested"])
        self.assertEqual(at_contradiction[0]["transitions"][0]["kind"], "contradicted")
        self.assertEqual(self.query(39), at_contradiction)
        self.assertEqual(self.query(40), [])
        expired = self.query(40, include_inactive=True)
        self.assertEqual(expired[0]["validity"], "invalidated")
        self.assertEqual([t["kind"] for t in expired[0]["transitions"]], ["contradicted", "invalidated"])

    def test_future_and_unsequenced_evidence_are_not_historically_visible(self):
        self.record("evidence.future", 11)
        self.store.record(record_id="evidence.legacy", kind="inference", source_id="legacy",
                          payload={"text": "unknown time"}, sequence=None, confidence=None,
                          confidence_basis="legacy")
        self.assertEqual(self.query(10), [])

    def test_retrieval_is_bounded_and_ordered_by_latest_valid_sequence(self):
        self.record("evidence.old", 1)
        self.record("evidence.new", 2)
        self.record("evidence.latest", 3)
        rows = self.query(3, limit=2)
        self.assertEqual([row["record_id"] for row in rows], ["evidence.latest", "evidence.new"])
        with self.assertRaises(ValueError):
            self.query(3, limit=501)

    def test_cross_scope_and_malformed_sequence_fail_before_read(self):
        self.record("evidence.a", 1)
        other = PersistenceScope(
            world_id="world.other", genesis_id=self.scope.genesis_id,
            profile=self.scope.profile, protocol=self.scope.protocol,
            controller_id=self.scope.controller_id, player_id=self.scope.player_id,
        )
        with self.assertRaises(PermissionError):
            self.store.retrieve(expected_scope=other, observation=self.observation(1),
                                validator=self.validator)
        for bad in (True, -1, 1.5, None):
            with self.assertRaises(ValueError):
                self.query(bad)
        with self.assertRaises(PermissionError):
            self.store.retrieve(expected_scope=self.scope, observation=self.observation(1), validator=None)

    def test_conflicting_lifecycle_transitions_at_same_sequence_fail_closed(self):
        self.record("evidence.a", 1)
        for transition_id, kind in (("transition.i", "invalidated"),
                                    ("transition.r", "reaffirmed")):
            self.store.transition(transition_id=transition_id, record_id="evidence.a",
                                  kind=kind, source_id=transition_id, sequence=2, payload={})
        with self.assertRaisesRegex(ValueError, "ambiguous evidence lifecycle"):
            self.query(2, include_inactive=True)

    def test_contradiction_and_reaffirmation_at_same_sequence_fail_closed(self):
        self.record("evidence.a", 1)
        for transition_id, kind in (("transition.c", "contradicted"),
                                    ("transition.r", "reaffirmed")):
            self.store.transition(transition_id=transition_id, record_id="evidence.a",
                                  kind=kind, source_id=transition_id, sequence=2, payload={})
        with self.assertRaisesRegex(ValueError, "ambiguous evidence lifecycle"):
            self.query(2, include_inactive=True)

    def test_inactive_recent_rows_do_not_hide_older_active_rows_from_limit(self):
        for sequence in range(1, 41):
            record_id = f"evidence.{sequence:02d}"
            self.record(record_id, sequence)
            if sequence > 5:
                self.store.transition(transition_id=f"invalid.{sequence:02d}", record_id=record_id,
                                     kind="invalidated", source_id=f"source:{sequence}",
                                     sequence=100, payload={})
        rows = self.query(100, limit=5)
        self.assertEqual([row["record_id"] for row in rows],
                         ["evidence.05", "evidence.04", "evidence.03", "evidence.02", "evidence.01"])

    def test_rebuild_and_legacy_memory_compaction_preserve_provenance(self):
        self.record("evidence.a", 1)
        self.store.transition(transition_id="transition.s", record_id="evidence.a",
                              kind="superseded", source_id="source:s", sequence=2, payload={})
        self.memory.remember("legacy consequence to prune", kind="consequence",
                             room="room.market", sequence=1)
        fact_id = self.memory.db.execute(
            "SELECT id FROM facts WHERE kind='consequence'"
        ).fetchone()[0]
        self.memory.db.execute(
            "INSERT INTO fact_embeddings(fact_id, model, dim, vec) VALUES (?, ?, ?, ?)",
            (fact_id, "test", 1, b"\\x00\\x00"),
        )
        before = (len(self.store.records()), len(self.store.transitions("evidence.a")))
        pruned = self.memory.compact(keep_stale=0, keep_consequences=0, max_relations=0)
        self.assertGreater(pruned, 0)
        self.assertEqual(self.memory.db.execute("SELECT count(*) FROM facts").fetchone()[0], 0)
        self.assertEqual(self.memory.db.execute("SELECT count(*) FROM fact_embeddings").fetchone()[0], 0)
        self.store.rebuild_indexes(expected_scope=self.scope)
        after = (len(self.store.records()), len(self.store.transitions("evidence.a")))
        self.assertEqual(after, before)
        self.assertEqual(self.query(2, include_inactive=True)[0]["validity"], "superseded")

    def test_compaction_preserves_open_goal_identity_and_unsettled_receipt(self):
        mind = self.root / "resident"
        step = AgendaStep(goal_kind="POST_CONTRACT", target_room="room.market",
                          status="active", created_seq=7, expires_seq=77,
                          step_id="goal.open-7")
        agenda = AgendaManager(steps=[step])
        self.assertTrue(agenda.retain_for_receipt(step.step_id))
        agenda.save(mind, updated_seq=10)

        journal = OutcomeJournal(mind)
        journal.begin_session()
        observation = self.observation(10)
        proposal = NS(action="CONTRACT_POST", target_id="contract.new", arguments={})
        receipt_id = journal.note(observation, proposal, metadata={"goal_id": step.step_id})
        self.assertIsNotNone(receipt_id)

        self.memory.compact(keep_stale=0, keep_consequences=0, max_relations=0)
        restored_agenda = AgendaManager.from_disk(mind)
        restored_step = next(s for s in restored_agenda.steps if s.step_id == "goal.open-7")
        self.assertEqual(restored_step.expires_seq, 77)
        self.assertEqual(restored_step.status, "active")
        self.assertEqual(restored_agenda.receipt_steps[0].step_id, "goal.open-7")
        restored_journal = OutcomeJournal(mind)
        self.assertEqual(len(restored_journal.rows), 1)
        self.assertEqual(restored_journal.rows[0]["status"], "unknown")
        self.assertEqual(restored_journal.rows[0]["goal_id"], "goal.open-7")

    def test_restart_preserves_historical_retrieval(self):
        self.record("evidence.a", 10)
        self.store.transition(transition_id="transition.i", record_id="evidence.a",
                              kind="invalidated", source_id="source:i", sequence=20, payload={})
        db_path = next(self.root.rglob("memory.db"))
        self.memory.close()
        connection = sqlite3.connect(db_path)
        reopened = NS(db=connection, scope=self.scope)
        store = EvidenceStore(reopened)
        validate = self.validator
        self.assertEqual(len(store.retrieve(expected_scope=self.scope,
            observation=self.observation(19), validator=validate)), 1)
        self.assertEqual(store.retrieve(expected_scope=self.scope,
            observation=self.observation(20), validator=validate), [])
        connection.close()
        self.memory = NS(close=lambda: None)

    def test_failed_index_rebuild_leaves_provenance_available_for_retry(self):
        self.record("evidence.a", 4)
        self.store.transition(transition_id="transition.c", record_id="evidence.a",
                              kind="contradicted", source_id="source:c", sequence=5, payload={})
        self.memory.db.execute("PRAGMA query_only=ON")
        with self.assertRaises(sqlite3.OperationalError):
            self.store.rebuild_indexes(expected_scope=self.scope)
        self.memory.db.execute("PRAGMA query_only=OFF")
        self.store.rebuild_indexes(expected_scope=self.scope)
        row = self.query(5)[0]
        self.assertEqual(row["record_id"], "evidence.a")
        self.assertTrue(row["contested"])
        self.assertEqual(len(row["transitions"]), 1)


if __name__ == "__main__":
    unittest.main()
