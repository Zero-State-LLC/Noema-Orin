"""Deterministic evidence aging on the existing Memory relation rows."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


def evaluate(rows, sequence=20, **kw):
    if importlib.util.find_spec("noema_orin.relationships") is None:
        return []
    from noema_orin.relationships import evaluate_relationships
    return evaluate_relationships(rows, sequence=sequence, **kw)


class RelationshipEvolutionTests(unittest.TestCase):
    def test_actual_memory_receipts_replay_once_and_no_note_leaks(self):
        from noema_orin.memory import Memory
        with tempfile.TemporaryDirectory() as directory:
            memory = Memory(Path(directory))
            try:
                memory.note_player("player.peer", "PRIVATE witnessed supply", sign=1, sequence=12)
                memory.note_player("player.peer", "PRIVATE witnessed supply", sign=1, sequence=12)
                rows = memory.db.execute("SELECT player_id,note,sign,sequence FROM relations").fetchall()
                result = evaluate(rows + rows)
                self.assertEqual(len(result), 1)
                self.assertEqual(result[0]["supporting"], 1)
                self.assertEqual(result[0]["evidence_status"], "OBSERVED")
                self.assertNotIn("PRIVATE", json.dumps(result))
                self.assertEqual(result[0]["provenance"][0]["sequence"], 12)
            finally:
                memory.close()

    def test_aging_changes_confidence_not_sign_or_permission(self):
        rows = [("p.1", "supply", 1, 10)]
        recent = evaluate(rows, 10)
        self.assertTrue(recent)
        aged = evaluate(rows, 1000)
        self.assertEqual(recent[0]["supporting"], aged[0]["supporting"])
        self.assertEqual(recent[0]["confidence"], "RECENT")
        self.assertEqual(aged[0]["confidence"], "STALE")
        self.assertEqual(aged[0]["recent_supporting"], 0)
        self.assertEqual(recent[0]["category"], "SUPPORTING_EVIDENCE")
        self.assertEqual(aged[0]["category"], "HISTORICAL_ONLY")
        self.assertNotIn("score", json.dumps(recent))
        self.assertNotIn("permission", json.dumps(recent))

    def test_contradictions_neutral_and_missing_sequences_are_not_trust_votes(self):
        rows = [("p.1", "one", 1, 12), ("p.1", "two", -1, 13),
                ("p.1", "met", 0, 14), ("p.2", "unverified", 1, None)]
        result = evaluate(rows)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["category"], "CONTESTED_EVIDENCE")
        self.assertEqual(result[0]["neutral"], 1)
        self.assertEqual(result[1]["category"], "UNKNOWN")
        self.assertEqual(result[1]["confidence"], "UNKNOWN")
        self.assertEqual(result[1]["supporting"], 0)

    def test_future_invalid_rows_abstain_and_input_order_does_not_change_projection(self):
        rows = [("p.1", "a", 1, 8), ("p.2", "b", 0, 9),
                ("p.3", "future", 1, 999), ("p.4", "bad", True, 8)]
        first = evaluate(rows)
        self.assertEqual(len(first), 2)
        self.assertEqual(first, evaluate(list(reversed(rows))))
        self.assertEqual(evaluate(rows, sequence=None), [])

    def test_same_sequence_rewording_does_not_multiply_interaction(self):
        result = evaluate([("p.1", "a", 1, 12), ("p.1", "rewritten", 1, 12)])
        self.assertTrue(result)
        self.assertEqual(result[0]["supporting"], 1)

    def test_bounded_receipts_players_and_provenance(self):
        rows = [(f"p.{n}", "private", 1, 1) for n in range(1000)]
        result = evaluate(rows)
        self.assertTrue(result)
        self.assertLessEqual(len(result), 32)
        self.assertTrue(all(len(row["provenance"]) <= 8 for row in result))

    def test_actual_accepted_supply_receipt_keeps_original_id_and_conflicts_abstain(self):
        receipt_id = "a" * 64
        note = "accepted SUPPLY receipt:" + receipt_id
        result = evaluate([("p.1", note, 1, 10)] * 2)
        self.assertEqual(result[0]["provenance"][0]["receipt_id"], receipt_id)
        conflict = evaluate([("p.1", note, 1, 10), ("p.1", note, 1, 11)])
        self.assertEqual(conflict[0]["supporting"], 0)
        self.assertEqual(conflict[0]["confidence"], "UNKNOWN")

    def test_recent_neutral_contact_does_not_refresh_old_signed_evidence(self):
        result = evaluate([("p.1", "old supply", 1, 1), ("p.1", "heard report", 0, 1000)], 1000)
        self.assertEqual(result[0]["category"], "HISTORICAL_ONLY")
        self.assertEqual(result[0]["confidence"], "STALE")
        self.assertEqual(evaluate([("p.1", "supply", 1, 1)], 100)[0]["confidence"], "AGING")

    def test_real_outcome_journal_acceptance_projection_and_rejection_abstention(self):
        from types import SimpleNamespace as NS
        from noema_orin.memory import Memory
        from noema_orin.outcome_memory import OutcomeJournal
        with tempfile.TemporaryDirectory() as directory:
            memory = Memory(Path(directory))
            try:
                for accepted in (True, False):
                    journal = OutcomeJournal(Path(directory) / str(accepted))
                    journal.begin_session()
                    action = NS(action="SUPPLY", target_id="player.peer", arguments={})
                    journal.note({"self": "player.self", "sequence": 10}, action)
                    report = NS(turns=[NS(proposal=action, ok=accepted, failure=None, reason=None,
                        result=NS(observation=None, settled=True, raw={},
                                  error=None if accepted else {"code": "FORBIDDEN"}))])
                    journal.reconcile(report, memory)
                rows = memory.db.execute("SELECT player_id,note,sign,sequence FROM relations").fetchall()
                self.assertEqual(len(rows), 1)
                result = evaluate(rows)
                self.assertEqual(result[0]["supporting"], 1)
                self.assertEqual(result[0]["provenance"][0]["source"], "accepted_supply_receipt")
            finally:
                memory.close()
