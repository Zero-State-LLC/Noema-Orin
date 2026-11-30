"""Stage-one labels require individually matched hosted terminal receipts."""
import importlib.util
import json
import unittest

import test_phase2_receipt_scope as receipt_fixtures

SDK = importlib.util.find_spec("noema_client") is not None


@unittest.skipUnless(SDK, "official client source integration profile")
class TransitionReceiptTests(unittest.TestCase):
    setUp = receipt_fixtures.ReceiptScopeTests.setUp
    observation = receipt_fixtures.ReceiptScopeTests.observation
    adapter = receipt_fixtures.ReceiptScopeTests.adapter

    def scenario(self, count=1):
        from noema_client.types import ActionProposal
        from noema_orin.transitions import TransitionLog
        adapter, _ = self.adapter()
        adapter.outcome_journal.begin_session()
        log = TransitionLog(adapter.mind_dir, scope=adapter.persistence_scope)
        log.new_session()
        adapter.transition_log = log
        proposals = []
        for index in range(count):
            proposal = ActionProposal(action="WAIT", arguments={"ordinal": index})
            before = self.observation(10 + index)
            adapter.outcome_journal.note(before, proposal)
            log.append(canonical=before, proposal=proposal, source="fixture")
            proposals.append(proposal)
        return adapter, proposals

    def turn(self, proposal, after, *, ok=True, settled=True, failure=None, status=200):
        from noema_client.types import CommandResult, TurnResult
        command = CommandResult(ok=ok, observation=after,
            error=None if ok else {"code": "NO_ENERGY"}, settled=settled,
            http_status=status, failure=failure, idempotency_key="fixture.key",
            request_id="fixture.request")
        return TurnResult(ok=ok, proposal=proposal, result=command, failure=failure)

    def report(self, turns):
        from noema_client.types import PlayReport
        return PlayReport(turns)

    def outcomes(self, adapter):
        return [json.loads(line) for line in adapter.transition_log.path.read_text().splitlines()
                if json.loads(line).get("kind") == "outcome"]

    def labels(self, adapter):
        return [(row["turn"], row["ok"]) for row in self.outcomes(adapter)]

    def test_missing_transition_append_cannot_shift_journal_receipt_onto_another_turn(self):
        from noema_client.types import ActionProposal
        from noema_orin.transitions import TransitionLog
        adapter, _ = self.adapter()
        adapter.outcome_journal.begin_session()
        adapter.transition_log = TransitionLog(adapter.mind_dir, scope=adapter.persistence_scope)
        adapter.transition_log.new_session()
        proposals = [ActionProposal(action="WAIT", arguments={"ordinal": i}) for i in range(2)]
        for i, proposal in enumerate(proposals):
            before = self.observation(10 + i)
            adapter.outcome_journal.note(before, proposal)
            # Actual scoped append declines the first row. The remaining same-verb
            # turn must not inherit its earlier neighbor's terminal receipt.
            logged_before = {"sequence": 10} if i == 0 else before
            adapter.transition_log.append(canonical=logged_before, proposal=proposal, source="fixture")
        rows = [json.loads(line) for line in adapter.transition_log.path.read_text().splitlines()]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["action"]["arguments"], {"ordinal": 1})
        report = self.report([self.turn(proposals[0], self.observation(11)),
                              self.turn(proposals[1], self.observation(12), settled=False)])
        adapter.reconcile_phase2(report)
        self.assertEqual(self.labels(adapter), [])
        self.assertEqual([row["status"] for row in adapter.outcome_journal.rows],
                         ["accepted", "unknown"])

    def test_overflow_65th_unscoped_receipt_is_not_labelled(self):
        adapter, proposals = self.scenario(65)
        self.assertEqual(len(adapter.outcome_journal.rows), 64)
        turns = [self.turn(p, self.observation(11 + i)) for i, p in enumerate(proposals)]
        turns[-1] = self.turn(proposals[-1], {"sequence": 75})
        adapter.reconcile_phase2(self.report(turns))
        self.assertEqual(self.labels(adapter), [(i, True) for i in range(64)])
        self.assertEqual(adapter.outcome_journal.overflow, 1)
        self.assertFalse(any(row.get("turn") == 64 for row in self.outcomes(adapter)))

    def test_unsettled_false_stays_unknown_even_with_conflicting_raw_scope(self):
        for changes in ({}, {"profile": "offline-spark"}, {"genesis_id": "fixture.other"}):
            with self.subTest(changes=changes):
                adapter, proposals = self.scenario()
                after = {**self.observation(11), **changes}
                adapter.reconcile_phase2(self.report([self.turn(proposals[0], after, settled=False)]))
                self.assertEqual(self.labels(adapter), [])
                self.assertEqual(adapter.outcome_journal.rows[0]["status"], "unknown")
                self.assertEqual(adapter.outcome_journal.processed, [])
                self.assertEqual(json.loads(adapter.outcome_journal.path.read_text())["pending"][0]["status"], "unknown")

    def test_settled_none_retains_journal_compatibility_but_not_terminal_label(self):
        adapter, proposals = self.scenario()
        counts = adapter.reconcile_phase2(self.report([
            self.turn(proposals[0], self.observation(11), settled=None)]))
        self.assertEqual(counts["accepted"], 1, "legacy journal acceptance remains compatible")
        self.assertEqual(adapter.outcome_journal.rows[0]["status"], "accepted")
        self.assertEqual(self.labels(adapter), [], "terminal training labels require explicit settlement")
        terminal = self.report([self.turn(proposals[0], self.observation(11), settled=True)])
        adapter.reconcile_phase2(terminal)
        adapter.reconcile_phase2(terminal)
        self.assertEqual(self.labels(adapter), [(0, True)])
        adapter, proposals = self.scenario()
        adapter.reconcile_phase2(self.report([self.turn(proposals[0], {"sequence": 11}, settled=None)]))
        self.assertEqual(self.labels(adapter), [])
        self.assertEqual(adapter.outcome_journal.rows[0]["status"], "unknown")

    def test_transport_ambiguity_never_becomes_terminal_rejection(self):
        for failure, status in (("RETRYABLE_TRANSPORT", 503), ("SETTLEMENT_RESYNC", 200)):
            with self.subTest(failure=failure):
                adapter, proposals = self.scenario()
                turn = self.turn(proposals[0], self.observation(11), ok=False,
                                 settled=None, failure=failure, status=status)
                adapter.reconcile_phase2(self.report([turn]))
                self.assertEqual(self.labels(adapter), [])
                self.assertEqual(adapter.outcome_journal.rows[0]["status"], "unknown")
                self.assertEqual(adapter.outcome_journal.processed, [])

    def test_terminal_rejection_with_none_settlement_is_distinct_from_transport(self):
        adapter, proposals = self.scenario()
        report = self.report([self.turn(proposals[0], self.observation(11), ok=False,
                                       settled=None, failure="ACTION_REJECTED", status=400)])
        adapter.reconcile_phase2(report)
        self.assertEqual(adapter.outcome_journal.rows[0]["status"], "rejected")
        self.assertEqual(self.labels(adapter), [(0, False)])
        adapter.reconcile_phase2(report)
        self.assertEqual(self.labels(adapter), [(0, False)])

    def test_conflicting_terminal_retry_cannot_flip_an_existing_label(self):
        adapter, proposals = self.scenario()
        adapter.reconcile_phase2(self.report([self.turn(proposals[0], self.observation(11))]))
        conflicting = self.report([self.turn(proposals[0], self.observation(11), ok=False,
                                             settled=True, failure="ACTION_REJECTED", status=400)])
        adapter.reconcile_phase2(conflicting)
        self.assertEqual(self.labels(adapter), [(0, True)])
        self.assertEqual(adapter.outcome_journal.rows[0]["status"], "accepted")

    def test_same_verb_different_proposal_does_not_shift_later_labels(self):
        from noema_client.types import ActionProposal
        adapter, proposals = self.scenario(3)
        altered = ActionProposal(action="WAIT", arguments={"ordinal": 999})
        turns = [self.turn(proposals[0], self.observation(11)),
                 self.turn(altered, self.observation(12)),
                 self.turn(proposals[2], self.observation(13))]
        adapter.reconcile_phase2(self.report(turns))
        self.assertEqual(self.labels(adapter), [(0, True)])
        self.assertEqual([row["status"] for row in adapter.outcome_journal.rows],
                         ["accepted", "unknown", "unknown"])

    def test_non_decided_sdk_rows_do_not_change_terminal_turn_ordinals(self):
        from noema_client.types import TurnResult
        adapter, proposals = self.scenario(2)
        turns = [TurnResult(ok=True, proposal=None, result=None),
                 self.turn(proposals[0], self.observation(11)),
                 self.turn(proposals[1], self.observation(12), ok=False,
                           settled=True, failure="ACTION_REJECTED", status=400)]
        report = self.report(turns)
        adapter.reconcile_phase2(report)
        self.assertEqual(self.labels(adapter), [(0, True), (1, False)])
        adapter.reconcile_phase2(report)
        self.assertEqual(self.labels(adapter), [(0, True), (1, False)])

    def test_missing_command_preserves_unknown_until_corrected_receipt(self):
        from noema_client.types import TurnResult
        adapter, proposals = self.scenario()
        adapter.reconcile_phase2(self.report([
            TurnResult(ok=False, proposal=proposals[0], result=None,
                       failure="RETRYABLE_TRANSPORT")]))
        self.assertEqual(self.labels(adapter), [])
        self.assertEqual(adapter.outcome_journal.rows[0]["status"], "unknown")
        self.assertEqual(adapter.outcome_journal.processed, [])
        good = self.report([self.turn(proposals[0], self.observation(11))])
        adapter.reconcile_phase2(good)
        adapter.reconcile_phase2(good)
        self.assertEqual(self.labels(adapter), [(0, True)])

    def test_mixed_known_rows_keep_original_ordinals_and_retry_exactly_once(self):
        adapter, proposals = self.scenario(4)
        turns = [self.turn(proposals[i], self.observation(11 + i)) for i in range(4)]
        turns[1] = self.turn(proposals[1], {**self.observation(12), "protocol": "wrong"})
        turns[2] = self.turn(proposals[2], self.observation(13), ok=False, settled=True,
                             failure="ACTION_REJECTED", status=400)
        report = self.report(turns)
        adapter.reconcile_phase2(report)
        self.assertEqual(self.labels(adapter), [(0, True), (2, False), (3, True)])
        self.assertEqual(adapter.outcome_journal.rows[1]["status"], "unknown")
        adapter.reconcile_phase2(report)
        self.assertEqual(self.labels(adapter), [(0, True), (2, False), (3, True)])
        turns[1] = self.turn(proposals[1], self.observation(12))
        corrected = self.report(turns)
        adapter.reconcile_phase2(corrected)
        self.assertEqual(self.labels(adapter), [(0, True), (2, False), (3, True), (1, True)])
        adapter.reconcile_phase2(corrected)
        self.assertEqual(len(self.outcomes(adapter)), 4)
        self.assertEqual([row["status"] for row in adapter.outcome_journal.rows],
                         ["accepted", "accepted", "rejected", "accepted"])


if __name__ == "__main__":
    unittest.main()
