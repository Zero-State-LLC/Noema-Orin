"""Observed social provenance must not become invented trust or repeated receipts."""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from noema_orin.memory import Memory
from noema_orin.orin_adapter import OrinAdapter


class RelationshipEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.memory = Memory(Path(self.tmp.name))
        self.addCleanup(self.memory.close)

    def test_exact_receipt_is_idempotent_but_contradictory_evidence_survives(self):
        for _ in range(3):
            self.memory.note_player("player.peer", "supplied cargo", sign=1, sequence=12)
        self.memory.note_player("player.peer", "refused agreement", sign=-1, sequence=13)
        self.assertEqual(self.memory.relations("player.peer"),
                         {"supporting": 1, "opposing": 1, "contested": True})

    def test_unnumbered_evidence_is_not_multiplied(self):
        for _ in range(2):
            self.memory.note_player("player.peer", "heard a report", sign=0, sequence=None)
        self.assertEqual(self.memory.db.execute("SELECT count(*) FROM relations").fetchone()[0], 1)

    def test_hearing_a_report_does_not_establish_source_reliability(self):
        adapter = SimpleNamespace(memory=self.memory)
        OrinAdapter._record_social_evidence(adapter, {
            "players_here": [], "rumor_lines": ["You heard a report from player.peer."]}, 14)
        rows = self.memory.db.execute("SELECT sign FROM relations").fetchall()
        self.assertEqual(rows, [(0,)], "contact is observed, source reliability is not")


if __name__ == "__main__":
    unittest.main()
