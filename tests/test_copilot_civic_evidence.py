"""Regression proofs for immutable civic evidence and scope receipt fences."""
import concurrent.futures
import sqlite3
import tempfile
import unittest
from pathlib import Path

from noema_orin.civic_projects import SharedProjects


class CopilotCivicEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "shared.db"
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.scope = "a" * 64
        self.store = SharedProjects(self.db, scope=self.scope)

    def observe(self, target="infra.one", room="room.one", condition=20, role="surveyor", sequence=10):
        return self.store.observe({"sequence": sequence, "location": {"room_id": room,
            "entities": [{"entity_id": target, "entity_type": "INFRASTRUCTURE", "condition": condition}]}}, role)

    def evidence(self, target="infra.one", **changes):
        return {"label": "OBSERVED", "status": "accepted", "settled": True, "scope": self.scope,
                "receipt_id": "receipt.one", "target_id": target, "action": "REPAIR",
                "before_sequence": 10, "after_sequence": 11, "before_condition": 20,
                "after_condition": 100, **changes}

    def projects(self):
        return {r["target_id"]: r["project_id"] for r in self.store.current_rows()}

    def test_same_sequence_room_and_condition_conflicts_do_not_merge_role(self):
        self.observe()
        before = self.store.current_rows()
        for room, condition in (("room.other", 20), ("room.one", 30), ("room.other", 30)):
            self.assertEqual(self.observe(room=room, condition=condition, role="founder"), 0)
            self.assertEqual(self.store.current_rows(), before)
        self.assertEqual(self.observe(role="custodian"), 1)
        self.assertEqual(self.store.current_rows()[0]["roles"], ["custodian", "surveyor"])

    def test_receipt_cannot_move_targets_or_roles_after_restart(self):
        self.observe()
        self.observe(target="infra.two")
        ids = self.projects()
        self.assertTrue(self.store.record_outcome(ids["infra.one"], "custodian", self.evidence()))
        self.store = SharedProjects(self.db, scope=self.scope)
        self.assertFalse(self.store.record_outcome(ids["infra.two"], "founder", self.evidence("infra.two")))
        self.assertEqual(self.store.snapshot()["contributions"], 1)

    def test_concurrent_two_targets_accept_exactly_one(self):
        self.observe()
        self.observe(target="infra.two")
        ids = self.projects()
        def write(target):
            db = sqlite3.connect(self.path, timeout=10)
            try:
                return SharedProjects(db, scope=self.scope).record_outcome(ids[target], "custodian", self.evidence(target))
            finally:
                db.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sum(pool.map(write, ids)), 1)

    def test_failed_save_rolls_back_fence_and_ack_loss_does_not_reapply(self):
        self.observe()
        project = self.projects()["infra.one"]
        self.db.execute("CREATE TRIGGER fail_save BEFORE INSERT ON civic_projects_v1 BEGIN SELECT RAISE(ABORT, 'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.record_outcome(project, "custodian", self.evidence())
        self.assertFalse(self.db.in_transaction)
        self.db.execute("DROP TRIGGER fail_save")
        self.assertTrue(self.store.record_outcome(project, "custodian", self.evidence()))
        self.assertFalse(SharedProjects(self.db, scope=self.scope).record_outcome(project, "founder", self.evidence()))

    def test_fence_survives_project_expiry_and_scope_isolation(self):
        self.observe()
        project = self.projects()["infra.one"]
        self.assertTrue(self.store.record_outcome(project, "custodian", self.evidence()))
        self.observe(target="infra.two", sequence=200)
        self.store = SharedProjects(self.db, scope=self.scope)
        second = self.projects()["infra.two"]
        evidence = self.evidence("infra.two", before_sequence=200, after_sequence=201)
        self.assertFalse(self.store.record_outcome(second, "founder", evidence))
        self.scope = "b" * 64
        self.store = SharedProjects(self.db, scope=self.scope)
        self.observe(target="infra.two", sequence=200)
        self.assertTrue(self.store.record_outcome(self.projects()["infra.two"], "founder",
                                                 evidence | {"scope": self.scope}))

    def test_legacy_receipts_backfill_before_cross_target_replay(self):
        self.observe()
        self.observe(target="infra.two")
        ids = self.projects()
        self.assertTrue(self.store.record_outcome(ids["infra.one"], "custodian", self.evidence()))
        self.db.execute("DROP TABLE civic_receipt_fence_v1")
        self.store = SharedProjects(self.db, scope=self.scope)
        self.assertFalse(self.store.record_outcome(ids["infra.two"], "founder", self.evidence("infra.two")))
        self.assertEqual(self.db.execute("SELECT count(*) FROM civic_receipt_fence_v1").fetchone()[0], 1)

    def test_scope_capacity_fails_closed_without_evicting_fences(self):
        self.observe()
        project = self.projects()["infra.one"]
        self.db.executemany("INSERT INTO civic_receipt_fence_v1 VALUES (?,?,?)",
                            [(self.scope, f"fixture.{i}", project) for i in range(2048)])
        self.db.commit()
        self.assertFalse(self.store.record_outcome(project, "custodian", self.evidence()))
        self.assertEqual(self.store.snapshot()["contributions"], 0)
        self.assertEqual(self.db.execute("SELECT count(*) FROM civic_receipt_fence_v1").fetchone()[0], 2048)
        self.assertEqual(SharedProjects(self.db, scope=self.scope).snapshot()["contributions"], 0)

    def test_wrong_original_target_does_not_consume_receipt(self):
        self.observe()
        project = self.projects()["infra.one"]
        self.assertFalse(self.store.record_outcome(project, "custodian", self.evidence("infra.two")))
        self.assertTrue(self.store.record_outcome(project, "custodian", self.evidence()))


if __name__ == "__main__":
    unittest.main()
