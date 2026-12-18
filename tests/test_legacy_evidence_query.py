import tempfile
import unittest
from pathlib import Path

from noema_orin.memory import Memory
from noema_orin.memory_evidence import EvidenceStore
from noema_orin.scope import PersistenceScope


class LegacyEvidenceQueryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.scope = PersistenceScope("world.test", "genesis.test", "offline", "test-v1", "ctrl.test", "player.test")
        self.memory = Memory.scoped(self.root, scope=self.scope)
        self.addCleanup(self.memory.close)
        self.store = EvidenceStore(self.memory)

    def remember(self, sequence):
        self.memory.remember("The Archive shelf", kind="lore", room="room.archive", sequence=sequence)
        self.store = EvidenceStore(self.memory)

    def query(self, sequence, **kwargs):
        observation = {"world_id": self.scope.world_id, "genesis_id": self.scope.genesis_id,
                       "self": self.scope.player_id, "sequence": sequence}
        def validator(record):
            return PersistenceScope.from_canonical(
                record, expected=self.scope, profile=self.scope.profile, protocol=self.scope.protocol,
                controller_id=self.scope.controller_id,
            )
        return self.store.retrieve(expected_scope=self.scope, observation=observation, validator=validator, **kwargs)

    def observation_fact(self, record_id):
        self.store.record(record_id=record_id, kind="observed_event", source_id="observation:9",
                          payload={"subject": record_id}, sequence=9, confidence=1.0,
                          confidence_basis="direct_observation")

    def test_only_latest_eligible_legacy_revision_occupies_mixed_retrieval_slots(self):
        self.observation_fact("typed.fact.a")
        self.observation_fact("typed.fact.b")
        for sequence in range(10, 55):
            self.remember(sequence)
        self.assertEqual(len(self.store.records()), 47)
        before = self.query(10, kind="legacy_unclassified")
        self.assertEqual([row["sequence"] for row in before], [10])
        mixed = self.query(54, limit=3)
        self.assertEqual([row["sequence"] for row in mixed], [54, 9, 9])
        self.assertEqual([row["record_id"] for row in mixed[1:]], ["typed.fact.a", "typed.fact.b"])
        self.assertEqual(self.query(54, kind="observed_event"), mixed[1:])
        self.assertEqual(mixed[0]["source_id"], before[0]["source_id"])

    def test_stale_latest_does_not_fall_back_and_revived_snapshot_remains_active(self):
        self.remember(10)
        self.memory.mark_stale(kind="lore", room="room.archive", keep=set(), sequence=20)
        self.store = EvidenceStore(self.memory)
        self.assertEqual([row["sequence"] for row in self.query(19)], [10])
        self.assertEqual(self.query(20), [])
        stale, = self.query(20, include_inactive=True)
        self.assertEqual(stale["validity"], "stale")
        self.assertTrue(stale["payload"]["stale"])
        self.remember(30)
        revived, = self.query(30)
        self.assertEqual(revived["sequence"], 30)
        self.assertEqual(revived["validity"], "active")
        self.assertEqual(len(self.store.records()), 3)

    def test_tied_snapshots_are_archived_without_a_same_sequence_winner(self):
        self.observation_fact("typed.fixture")
        self.remember(10)
        self.remember(20)
        self.memory.mark_stale(kind="lore", room="room.archive", keep=set(), sequence=20)
        self.store = EvidenceStore(self.memory)
        self.assertEqual([row["sequence"] for row in self.query(19, kind="legacy_unclassified")], [10])
        self.assertEqual(self.query(20, kind="legacy_unclassified"), [])
        self.assertEqual(self.query(20, kind="legacy_unclassified", include_inactive=True), [])
        self.assertEqual([row["record_id"] for row in self.query(20, limit=1)], ["typed.fixture"])
        self.assertEqual(len([row for row in self.store.records() if row["sequence"] == 20]), 2)
        self.remember(21)
        self.assertEqual([row["sequence"] for row in self.query(21, kind="legacy_unclassified")], [21])

    def test_late_older_snapshot_is_archive_only_even_after_restart(self):
        self.remember(10)
        self.remember(30)
        self.remember(20)
        self.remember(20)
        self.assertEqual([record["sequence"] for record in self.store.records()], [10, 20, 30])
        self.assertEqual([row["sequence"] for row in self.query(20, include_inactive=True)], [10])
        self.assertEqual([row["sequence"] for row in self.query(30)], [30])
        self.memory.close()
        self.memory = Memory.scoped(self.root, scope=self.scope)
        self.addCleanup(self.memory.close)
        self.store = EvidenceStore(self.memory)
        self.assertEqual([row["sequence"] for row in self.query(29)], [10])
        self.remember(10)
        self.assertEqual([row["sequence"] for row in self.query(29)], [10])
        self.assertEqual(len(self.store.records()), 3)

    def test_existing_revisions_without_intake_metadata_keep_their_world_sequence(self):
        self.remember(10)
        self.remember(30)
        self.remember(20)
        before = self.store.records()
        # Simulate the preceding schema, where these records existed with no
        # durable indication of intake order.
        with self.memory.db:
            self.memory.db.execute("DROP TABLE memory_legacy_projection_exclusions")
            self.memory.db.execute("DROP INDEX memory_evidence_legacy_timeline")
        self.store = EvidenceStore(self.memory)
        self.assertEqual(self.store.records(), before)
        self.assertEqual([row["sequence"] for row in self.query(20)], [20])
        self.assertEqual([row["sequence"] for row in self.query(30)], [30])
        self.assertEqual(self.memory.db.execute("SELECT count(*) FROM memory_legacy_projection_exclusions").fetchone(), (0,))
