import tempfile
import unittest
from pathlib import Path

from noema_orin.memory import Memory
from noema_orin.memory_evidence import EvidenceStore
from noema_orin.scope import PersistenceScope


class EvidenceStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.scope = PersistenceScope(
            world_id="world.test",
            genesis_id="genesis.test",
            profile="offline-test",
            protocol="test-v1",
            controller_id="controller.one",
            player_id="player.one",
        )
        self.memory = Memory.scoped(self.root / "mind", scope=self.scope)
        self.store = EvidenceStore(self.memory)

    def tearDown(self):
        self.memory.close()
        self.tmp.cleanup()

    def test_scoped_records_survive_restart_with_complete_provenance(self):
        self.store.record(
            record_id="evidence.one",
            kind="observed_event",
            source_id="observation.12",
            payload={"event": "door opened"},
            sequence=12,
            confidence=0.9,
            confidence_basis="direct_observation",
        )
        self.memory.close()
        reopened = Memory.scoped(self.root / "mind", scope=self.scope)
        try:
            rows = EvidenceStore(reopened).records()
        finally:
            reopened.close()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["record_id"], "evidence.one")
        self.assertEqual(rows[0]["world_id"], "world.test")
        self.assertEqual(rows[0]["genesis_id"], "genesis.test")
        self.assertEqual(rows[0]["player_id"], "player.one")
        self.assertEqual(rows[0]["payload"], {"event": "door opened"})
        self.assertEqual(rows[0]["confidence_basis"], "direct_observation")

    def test_same_id_same_assertion_is_idempotent_and_conflict_is_rejected(self):
        kwargs = dict(
            record_id="evidence.same",
            kind="inference",
            source_id="reflection.1",
            payload={"claim": "the relay is damaged"},
            sequence=14,
            confidence=0.6,
            confidence_basis="derived_from_observations",
        )
        self.store.record(**kwargs)
        self.store.record(**kwargs)
        self.assertEqual(len(self.store.records()), 1)
        with self.assertRaises(ValueError):
            self.store.record(**{**kwargs, "payload": {"claim": "different"}})

    def test_distinct_assertions_from_one_source_remain_distinct(self):
        common = dict(kind="observed_event", source_id="observation.15", sequence=15,
                      confidence=1.0, confidence_basis="direct_observation")
        self.store.record(record_id="evidence.a", payload={"event": "a"}, **common)
        self.store.record(record_id="evidence.b", payload={"event": "b"}, **common)
        self.assertEqual({row["record_id"] for row in self.store.records()}, {"evidence.a", "evidence.b"})

    def test_transitions_are_append_only_idempotent_and_scope_bound(self):
        self.store.record(
            record_id="evidence.old", kind="observed_event", source_id="observation.16",
            payload={"condition": "intact"}, sequence=16, confidence=1.0,
            confidence_basis="direct_observation",
        )
        args = dict(
            transition_id="transition.1", record_id="evidence.old", kind="contradicted",
            source_id="observation.17", sequence=17, payload={"condition": "damaged"},
        )
        self.store.transition(**args)
        self.store.transition(**args)
        self.assertEqual(len(self.store.transitions("evidence.old")), 1)
        with self.assertRaises(ValueError):
            self.store.transition(**{**args, "payload": {"condition": "unknown"}})
        self.assertEqual(self.store.transitions("evidence.old")[0]["world_id"], "world.test")

    def test_unscoped_legacy_memory_is_not_opened_or_migrated(self):
        legacy_root = self.root / "legacy"
        legacy = Memory(legacy_root)
        legacy.remember("legacy fact", kind="note", room=None, sequence=1)
        legacy.close()
        reopened = Memory(legacy_root)
        with self.assertRaises(ValueError):
            EvidenceStore(reopened)
        tables = {row[0] for row in reopened.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        reopened.close()
        self.assertNotIn("memory_evidence", tables)
        self.assertNotIn("memory_evidence_transitions", tables)

    def test_malformed_records_fail_before_write(self):
        invalid = [
            dict(record_id="", kind="observed_event", source_id="source", payload={}, sequence=1,
                 confidence=1.0, confidence_basis="direct"),
            dict(record_id="ok", kind="model_claim", source_id="source", payload={}, sequence=1,
                 confidence=1.0, confidence_basis="direct"),
            dict(record_id="ok", kind="observed_event", source_id="source", payload={"bad": object()},
                 sequence=1, confidence=1.0, confidence_basis="direct"),
            dict(record_id="ok", kind="observed_event", source_id="source", payload={}, sequence=True,
                 confidence=1.0, confidence_basis="direct"),
            dict(record_id="ok", kind="observed_event", source_id="source", payload={}, sequence=1,
                 confidence=float("nan"), confidence_basis="direct"),
        ]
        for record in invalid:
            with self.subTest(record=record):
                with self.assertRaises((TypeError, ValueError)):
                    self.store.record(**record)
        self.assertEqual(self.store.records(), [])


    def test_scope_isolation_uses_distinct_resident_world_and_genesis_namespaces(self):
        self.store.record(
            record_id="evidence.private", kind="observed_event", source_id="observation.18",
            payload={"event": "private"}, sequence=18, confidence=1.0,
            confidence_basis="direct_observation",
        )
        for suffix, changes in (
            ("resident", {"player_id": "player.two"}),
            ("world", {"world_id": "world.other"}),
            ("genesis", {"genesis_id": "genesis.other"}),
        ):
            scope_values = {
                "world_id": "world.test", "genesis_id": "genesis.test",
                "profile": "offline-test", "protocol": "test-v1",
                "controller_id": "controller.one", "player_id": "player.one",
            }
            scope_values.update(changes)
            other = Memory.scoped(self.root / "mind", scope=PersistenceScope(**scope_values))
            try:
                self.assertEqual(EvidenceStore(other).records(), [], suffix)
            finally:
                other.close()

    def test_migration_preserves_existing_scoped_facts_as_unclassified(self):
        self.memory.remember(
            "old note from before typed evidence", kind="note", room="room.archive", sequence=21
        )
        migrated = EvidenceStore(self.memory).records()
        self.assertEqual(len(migrated), 1)
        self.assertEqual(migrated[0]["kind"], "legacy_unclassified")
        self.assertEqual(migrated[0]["payload"]["text"], "old note from before typed evidence")
        self.assertEqual(migrated[0]["payload"]["room"], "room.archive")
        self.assertEqual(
            self.memory.db.execute("PRAGMA user_version").fetchone()[0], 1
        )
        fact = self.memory.db.execute("SELECT text FROM facts").fetchone()
        self.assertEqual(fact[0], "old note from before typed evidence")


    def test_null_scope_rows_are_rejected_and_failed_migration_rolls_back(self):
        db = self.memory.db
        db.execute("DROP INDEX memory_evidence_source")
        db.execute("DROP INDEX memory_evidence_transition_record")
        db.execute("DROP TABLE memory_evidence_transitions")
        db.execute("DROP TABLE memory_evidence")
        db.execute("PRAGMA user_version=0")
        db.commit()
        db.execute(
            "CREATE TABLE memory_evidence (world_id TEXT, genesis_id TEXT, profile TEXT, "
            "protocol TEXT, controller_id TEXT, player_id TEXT, record_id TEXT, kind TEXT, "
            "source_id TEXT, payload_json TEXT, sequence INTEGER, confidence REAL, "
            "confidence_basis TEXT, schema_version INTEGER)"
        )
        db.execute(
            "INSERT INTO memory_evidence VALUES (NULL, 'genesis.test', 'offline-test', "
            "'test-v1', 'controller.one', 'player.one', 'bad', 'inference', 'src', '{}', "
            "1, 0.5, 'basis', 1)"
        )
        db.commit()
        with self.assertRaises(ValueError):
            EvidenceStore(self.memory)
        tables = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )}
        self.assertNotIn("memory_evidence_transitions", tables)
        self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 0)

    def test_payload_requires_string_object_keys_and_finite_json(self):
        for payload in ({1: "not a string key"}, {"nested": [float("inf")]}):
            with self.subTest(payload=payload):
                with self.assertRaises((TypeError, ValueError)):
                    self.store.record(
                        record_id="invalid.payload", kind="inference", source_id="source",
                        payload=payload, sequence=1, confidence=0.5,
                        confidence_basis="inference",
                    )
        self.assertEqual(self.store.records(), [])


if __name__ == "__main__":
    unittest.main()
