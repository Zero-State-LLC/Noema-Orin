"""Shared advisory projects require observations and accepted original-target evidence."""
import concurrent.futures
import importlib
import importlib.util
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from noema_orin.memory import WorldMap


class CivicProjectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.world = WorldMap(self.root)
        self.addCleanup(self.world.close)
        self.scope = "a" * 64

    def store(self, db=None, scope=None, **kwargs):
        self.assertIsNotNone(importlib.util.find_spec("noema_orin.civic_projects"),
                             "Shared civic projects must retain cross-role observed needs")
        cls = importlib.import_module("noema_orin.civic_projects").SharedProjects
        return cls(self.world.db if db is None else db, scope=self.scope if scope is None else scope, **kwargs)

    def observation(self, seq=10, condition=20, target="infra.one", materials=False):
        return {"sequence": seq, "self": "PRIVATE_PLAYER_SENTINEL", "private_prompt": "PRIVATE_TEXT_SENTINEL",
                "location": {"room_id": "room.one", "entities": [
                    {"entity_id": target, "entity_type": "INFRASTRUCTURE", "condition": condition,
                     "private_note": "PRIVATE_TEXT_SENTINEL"}]},
                "affordances": ([{"action": "REPAIR", "target_id": target, "available": False,
                                  "reason": "INSUFFICIENT_MATERIALS"}] if materials else [])}

    def evidence(self, **changes):
        result = {"label": "OBSERVED", "status": "accepted", "settled": True,
                  "scope": self.scope, "receipt_id": "receipt.one", "target_id": "infra.one", "action": "REPAIR",
                  "before_sequence": 10, "after_sequence": 11, "before_condition": 20, "after_condition": 100}
        result.update(changes)
        return result

    def test_cross_role_identity_dependencies_and_redaction(self):
        store = self.store()
        self.assertEqual(store.observe(self.observation(materials=True), "surveyor"), 1)
        first = store.current_rows()[0]
        store.observe(self.observation(seq=11, materials=True), "custodian")
        row = store.current_rows()[0]
        self.assertEqual(row["project_id"], first["project_id"])
        self.assertEqual(row["roles"], ["custodian", "surveyor"])
        self.assertEqual(row["dependencies"]["materials"], "required")
        self.assertEqual(row["dependencies"]["work"], "blocked")
        self.assertNotIn("PRIVATE", json.dumps(row))
        self.assertNotIn("infra.one", json.dumps(store.snapshot()))
        self.assertEqual(store.snapshot()["blocked_materials"], 1)

    def test_restoration_observed_is_not_accepted_contribution(self):
        store = self.store()
        store.observe(self.observation(), "surveyor")
        store.observe(self.observation(seq=11, condition=100), "custodian")
        row = store.current_rows()[0]
        self.assertEqual(row["status"], "restored_observed")
        self.assertEqual(row["contributions"], 0)
        self.assertEqual(store.snapshot()["completed"], 0)
        self.assertTrue(store.record_outcome(row["project_id"], "custodian", self.evidence()))
        self.assertFalse(store.record_outcome(row["project_id"], "custodian", self.evidence()))
        self.assertEqual(store.snapshot()["completed"], 1)
        self.assertEqual(store.current_rows()[0]["contributions"], 1)

    def test_invalid_unknown_rejected_or_wrong_target_proof_cannot_complete(self):
        store = self.store()
        store.observe(self.observation(), "custodian")
        project = store.current_rows()[0]["project_id"]
        for changes in ({"status": "unknown"}, {"status": "rejected"}, {"settled": False},
                        {"target_id": "infra.other"}, {"scope": "b" * 64}, {"label": "INFERRED"},
                        {"before_sequence": True}, {"after_sequence": 10}, {"after_condition": 20},
                        {"before_sequence": 9}, {"private_prompt": "PRIVATE"}, {"receipt_id": ""}):
            with self.subTest(changes=changes):
                self.assertFalse(store.record_outcome(project, "custodian", self.evidence(**changes)))
        self.assertEqual(store.snapshot()["completed"], 0)
        self.assertEqual(store.snapshot()["contributions"], 0)

    def test_partial_progress_restart_and_new_damage_reopens_need(self):
        store = self.store()
        store.observe(self.observation(), "custodian")
        project = store.current_rows()[0]["project_id"]
        self.assertTrue(store.record_outcome(project, "custodian", self.evidence(after_condition=50)))
        self.assertEqual(store.snapshot()["completed"], 0)
        restarted = self.store()
        self.assertEqual(restarted.snapshot()["contributions"], 1)
        self.assertTrue(restarted.record_outcome(project, "custodian", self.evidence(
            receipt_id="receipt.two", before_sequence=11, after_sequence=12, before_condition=50)))
        restarted.observe(self.observation(seq=13, condition=10), "surveyor")
        self.assertEqual(restarted.current_rows()[0]["status"], "active")
        self.assertFalse(restarted.record_outcome(project, "custodian", self.evidence(receipt_id="old.replay")))
        restarted.observe(self.observation(seq=9, condition=100), "founder")
        self.assertEqual(restarted.current_rows()[0]["condition"], 10)

    def test_scope_ttl_bounds_and_no_empty_or_noninfra_needs(self):
        store = self.store(ttl=4)
        for i in range(70):
            store.observe(self.observation(seq=10, target=f"infra.{i}"), "surveyor")
        self.assertEqual(len(store.current_rows()), 64)
        self.assertEqual(store.current_rows(current_seq=15), [])
        self.assertEqual(self.store(scope="b" * 64).current_rows(), [])
        for scope in ("", "not-verified", "../escape"):
            with self.assertRaises(ValueError):
                self.store(scope=scope)
        empty = self.store(scope="c" * 64)
        obs = self.observation()
        obs["location"]["entities"][0]["entity_type"] = "PLAYER"
        self.assertEqual(empty.observe(obs, "surveyor"), 0)
        self.assertEqual(empty.observe(self.observation(condition=100), "surveyor"), 0)
        self.assertEqual(empty.current_rows(), [])

    def test_physical_world_genesis_profile_protocol_partition(self):
        from noema_orin.scope import PersistenceScope

        original = dict(world_id="fixture.world", genesis_id="fixture.genesis", profile="hosted",
                        protocol="v1", controller_id="controller.one", player_id="player.one")
        scope = PersistenceScope(**original)
        shared_hash = scope.shared_path(self.root).parent.name
        with WorldMap.scoped(self.root, scope=scope) as world:
            store = self.store(db=world.db, scope=shared_hash)
            store.observe(self.observation(), "surveyor")
            project = store.current_rows()[0]["project_id"]
        peer = PersistenceScope(**{**original, "controller_id": "controller.peer", "player_id": "player.peer"})
        with WorldMap.scoped(self.root, scope=peer) as world:
            self.assertEqual(self.store(db=world.db, scope=shared_hash).current_rows()[0]["project_id"], project)
        for field in ("world_id", "genesis_id", "profile", "protocol"):
            alternate = PersistenceScope(**{**original, field: "other"})
            with WorldMap.scoped(self.root, scope=alternate) as world:
                store = self.store(db=world.db, scope=alternate.shared_path(self.root).parent.name)
                self.assertEqual(store.current_rows(), [])
                self.assertFalse(store.record_outcome(project, "custodian", self.evidence(scope=store.scope)))

    def test_conflicts_capacity_and_atomic_failure(self):
        store = self.store()
        store.observe(self.observation(), "custodian")
        project = store.current_rows()[0]["project_id"]
        store.observe(self.observation(seq=11, condition=30), "surveyor")
        self.assertFalse(store.record_outcome(project, "custodian", self.evidence()))
        self.assertTrue(store.record_outcome(project, "custodian", self.evidence(after_condition=30)))
        self.assertFalse(store.record_outcome(project, "custodian", self.evidence(receipt_id="alternate", after_condition=30)))
        for index in range(1, 32):
            self.assertTrue(store.record_outcome(project, "custodian", self.evidence(
                receipt_id=f"receipt.{index}", before_sequence=10 + index, after_sequence=11 + index,
                before_condition=29 + index, after_condition=30 + index)))
        self.assertFalse(store.record_outcome(project, "custodian", self.evidence(
            receipt_id="over.capacity", before_sequence=42, after_sequence=43,
            before_condition=61, after_condition=62)))
        before = store.current_rows()
        self.world.db.execute("CREATE TRIGGER fail_civic BEFORE INSERT ON civic_projects_v1 BEGIN SELECT RAISE(ABORT, 'fixture failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            store.observe(self.observation(seq=100, target="infra.new"), "surveyor")
        self.assertFalse(self.world.db.in_transaction)
        self.assertEqual(store.current_rows(), before)
        self.assertEqual(store.observe(self.observation(seq=2**63 - 1), "custodian"), 0)
        self.assertEqual(store.observe(self.observation(), []), 0)
        self.assertFalse(store.record_outcome(project, [], self.evidence()))

    def test_same_sequence_before_condition_conflict_cannot_contribute(self):
        store = self.store()
        store.observe(self.observation(), "surveyor")
        project = store.current_rows()[0]["project_id"]
        for condition in (0, 10, 30):
            with self.subTest(condition=condition):
                self.assertFalse(store.record_outcome(project, "custodian", self.evidence(before_condition=condition)))
                self.assertEqual(store.snapshot()["contributions"], 0)
        self.assertTrue(store.record_outcome(project, "custodian", self.evidence()))
        self.assertEqual(store.snapshot()["completed"], 1)

    def test_caller_transaction_untouched(self):
        store = self.store()
        self.world.db.execute("CREATE TABLE caller(value)")
        self.world.db.execute("INSERT INTO caller VALUES (1)")
        with self.assertRaises(ValueError):
            store.observe(self.observation(), "surveyor")
        with self.assertRaises(ValueError):
            self.store()
        self.assertTrue(self.world.db.in_transaction)
        self.assertEqual(self.world.db.execute("SELECT * FROM caller").fetchall(), [(1,)])
        self.world.db.rollback()
        self.assertEqual(store.current_rows(), [])

    def test_concurrent_writers_duplicate_receipt_and_restart(self):
        store = self.store()
        store.observe(self.observation(), "surveyor")
        project = store.current_rows()[0]["project_id"]
        path = self.root / "shared" / "map.db"

        def write(index):
            db = sqlite3.connect(path, timeout=10)
            try:
                shared = self.store(db=db)
                shared.observe(self.observation(seq=10), "custodian" if index % 2 else "surveyor")
                return shared.record_outcome(project, "custodian", self.evidence())
            finally:
                db.close()

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            accepted = list(pool.map(write, range(8)))
        self.assertEqual(sum(accepted), 1)
        self.assertEqual(self.store().snapshot()["contributions"], 1)
        self.assertEqual(self.store().snapshot()["completed"], 1)


if __name__ == "__main__":
    unittest.main()
