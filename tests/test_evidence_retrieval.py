import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from noema_orin.memory import Memory
from noema_orin.memory_evidence import EvidenceStore
from noema_orin.scope import PersistenceScope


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

    def test_historical_retrieval_applies_transition_cutoff(self):
        self.record("evidence.a", 10)
        self.store.transition(transition_id="transition.c", record_id="evidence.a",
                              kind="contradicted", source_id="source:c", sequence=30,
                              payload={"reason": "new evidence"})
        self.store.transition(transition_id="transition.i", record_id="evidence.a",
                              kind="invalidated", source_id="source:i", sequence=40,
                              payload={"reason": "expired"})
        self.assertEqual(len(self.store.retrieve(expected_scope=self.scope, as_of_sequence=29)), 1)
        at_contradiction = self.store.retrieve(expected_scope=self.scope, as_of_sequence=30)
        self.assertEqual(len(at_contradiction), 1)
        self.assertTrue(at_contradiction[0]["contested"])
        self.assertEqual(at_contradiction[0]["transitions"][0]["kind"], "contradicted")
        self.assertEqual(self.store.retrieve(expected_scope=self.scope, as_of_sequence=39), at_contradiction)
        self.assertEqual(self.store.retrieve(expected_scope=self.scope, as_of_sequence=40), [])
        expired = self.store.retrieve(expected_scope=self.scope, as_of_sequence=40, include_inactive=True)
        self.assertEqual(expired[0]["validity"], "invalidated")
        self.assertEqual([t["kind"] for t in expired[0]["transitions"]], ["contradicted", "invalidated"])

    def test_future_and_unsequenced_evidence_are_not_historically_visible(self):
        self.record("evidence.future", 11)
        self.store.record(record_id="evidence.legacy", kind="inference", source_id="legacy",
                          payload={"text": "unknown time"}, sequence=None, confidence=None,
                          confidence_basis="legacy")
        self.assertEqual(self.store.retrieve(expected_scope=self.scope, as_of_sequence=10), [])

    def test_cross_scope_and_malformed_sequence_fail_before_read(self):
        self.record("evidence.a", 1)
        other = PersistenceScope(
            world_id="world.other", genesis_id=self.scope.genesis_id,
            profile=self.scope.profile, protocol=self.scope.protocol,
            controller_id=self.scope.controller_id, player_id=self.scope.player_id,
        )
        with self.assertRaises(PermissionError):
            self.store.retrieve(expected_scope=other, as_of_sequence=1)
        for bad in (True, -1, 1.5, None):
            with self.assertRaises(ValueError):
                self.store.retrieve(expected_scope=self.scope, as_of_sequence=bad)

    def test_conflicting_lifecycle_transitions_at_same_sequence_fail_closed(self):
        self.record("evidence.a", 1)
        for transition_id, kind in (("transition.i", "invalidated"),
                                    ("transition.r", "reaffirmed")):
            self.store.transition(transition_id=transition_id, record_id="evidence.a",
                                  kind=kind, source_id=transition_id, sequence=2, payload={})
        with self.assertRaisesRegex(ValueError, "ambiguous evidence lifecycle"):
            self.store.retrieve(expected_scope=self.scope, as_of_sequence=2, include_inactive=True)

    def test_rebuild_and_legacy_memory_compaction_preserve_provenance(self):
        self.record("evidence.a", 1)
        self.store.transition(transition_id="transition.s", record_id="evidence.a",
                              kind="superseded", source_id="source:s", sequence=2, payload={})
        before = (len(self.store.records()), len(self.store.transitions("evidence.a")))
        self.memory.compact(keep_stale=0, keep_consequences=0, max_relations=0)
        self.store.rebuild_indexes(expected_scope=self.scope)
        after = (len(self.store.records()), len(self.store.transitions("evidence.a")))
        self.assertEqual(after, before)
        self.assertEqual(self.store.retrieve(expected_scope=self.scope, as_of_sequence=2,
                                             include_inactive=True)[0]["validity"], "superseded")

    def test_restart_preserves_historical_retrieval(self):
        self.record("evidence.a", 10)
        self.store.transition(transition_id="transition.i", record_id="evidence.a",
                              kind="invalidated", source_id="source:i", sequence=20, payload={})
        db_path = next(self.root.rglob("memory.db"))
        self.memory.close()
        connection = sqlite3.connect(db_path)
        reopened = SimpleNamespace(db=connection, scope=self.scope)
        store = EvidenceStore(reopened)
        self.assertEqual(len(store.retrieve(expected_scope=self.scope, as_of_sequence=19)), 1)
        self.assertEqual(store.retrieve(expected_scope=self.scope, as_of_sequence=20), [])
        connection.close()
        self.memory = SimpleNamespace(close=lambda: None)


if __name__ == "__main__":
    unittest.main()
