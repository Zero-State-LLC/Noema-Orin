import tempfile
import unittest
from pathlib import Path

from noema_orin.memory import Memory
from noema_orin.memory_evidence import EvidenceStore
from noema_orin.scope import PersistenceScope


class LegacyEvidenceRefreshTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.scope = PersistenceScope("world.test", "genesis.test", "offline", "test-v1", "ctrl.test", "player.test")

    def open_memory(self):
        return Memory.scoped(self.root, scope=self.scope)

    def test_restart_retains_initial_fact_and_imports_stale_and_refresh_as_immutable_snapshots(self):
        with self.open_memory() as memory:
            memory.remember("Earlier archive condition", kind="lore", room="room.archive", sequence=11)
            store = EvidenceStore(memory)
            initial, = store.records()
            store.record(record_id="observation.typed", kind="observed_event", source_id="observation:12",
                         payload={"subject": "archive"}, sequence=12, confidence=1.0,
                         confidence_basis="direct_observation")
            typed = store.records()[1]
            store.transition(transition_id="transition.typed", record_id=typed["record_id"], kind="contradicted",
                             source_id="observation:13", sequence=13, payload={"reason": "new observation"})
            transitions = store.transitions(typed["record_id"])
            memory.mark_stale(kind="lore", room="room.archive", keep=set(), sequence=20)
        with self.open_memory() as memory:
            first = EvidenceStore(memory)
            stale = first.records()[-1]
            self.assertEqual(stale["sequence"], 20)
            self.assertTrue(stale["payload"]["stale"])
            self.assertEqual(stale["payload"]["source_sequence"], 11)
            self.assertEqual(stale["source_id"], initial["source_id"])
            self.assertNotEqual(stale["record_id"], initial["record_id"])
            memory.remember("Earlier archive condition", kind="lore", room="room.archive", sequence=27)
        with self.open_memory() as memory:
            second = EvidenceStore(memory)
            rows = second.records()
            self.assertEqual(rows[:3], [initial, typed, stale])
            self.assertEqual(second.transitions(typed["record_id"]), transitions)
            self.assertEqual(initial["record_id"], "legacy.fact.1")
            refreshed = rows[3]
            self.assertEqual(refreshed["sequence"], 27)
            self.assertEqual(refreshed["source_id"], initial["source_id"])
            self.assertEqual(refreshed["payload"]["source_sequence"], 27)
            self.assertFalse(refreshed["payload"]["stale"])
            self.assertEqual(refreshed["kind"], "legacy_unclassified")
            self.assertIsNone(refreshed["confidence"])
            self.assertEqual(EvidenceStore(memory).records(), rows)
            memory.remember("Earlier archive condition", kind="lore", room="room.archive", sequence=11)
            self.assertEqual(EvidenceStore(memory).records(), rows)

    def test_reused_sqlite_row_id_starts_a_new_legacy_lineage(self):
        with self.open_memory() as memory:
            memory.remember("Prior workshop outcome", kind="consequence", room="room.archive", sequence=11)
            initial, = EvidenceStore(memory).records()
            memory.compact(keep_consequences=0)
            memory.remember("Different workshop outcome", kind="consequence", room="room.archive", sequence=20)
            self.assertEqual(memory.db.execute("SELECT id FROM facts").fetchall(), [(1,)])
            first_rows = EvidenceStore(memory).records()
            original, replacement = first_rows
            self.assertEqual(original, initial)
            self.assertNotEqual(original["source_id"], replacement["source_id"])
            memory.remember("Different workshop outcome", kind="consequence", room="room.archive", sequence=25)
            rows = EvidenceStore(memory).records()
            self.assertEqual(rows[:2], first_rows)
            self.assertEqual(rows[2]["source_id"], replacement["source_id"])
            self.assertNotEqual(rows[2]["record_id"], replacement["record_id"])
            self.assertEqual(EvidenceStore(memory).records(), rows)

    def test_typed_record_on_initial_legacy_identifier_still_refuses_import(self):
        with self.open_memory() as memory:
            store = EvidenceStore(memory)
            store.record(record_id="legacy.fact.1", kind="observed_event", source_id="observation:11",
                         payload={"subject": "archive"}, sequence=11, confidence=1.0,
                         confidence_basis="direct_observation")
            before = store.records()
            memory.remember("Earlier archive condition", kind="lore", room="room.archive", sequence=11)
            with self.assertRaisesRegex(ValueError, "evidence record ID reused with different content"):
                EvidenceStore(memory)
            self.assertEqual(store.records(), before)
