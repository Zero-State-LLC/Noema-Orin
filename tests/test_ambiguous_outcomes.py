"""Lost replies are unknown settlement, not permission to replay a one-shot.

The optional SDK cases mirror HTTPTransport.command's exhausted transport result
and classify()'s HTTP 5xx/store-conflict classifications, without any network I/O.
The namespace cases always run when the optional client is not installed.
"""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

from noema_orin.outcome_memory import OutcomeJournal

try:
    from noema_client.errors import FailureClass
    from noema_client.types import ActionProposal, CommandResult, TurnResult
except ImportError:
    ActionProposal = None


class RecordingMemory:
    def __init__(self):
        self.facts = []

    def remember(self, text, **kwargs):
        self.facts.append((text, kwargs))


def proposal(sdk=False):
    cls = ActionProposal if sdk else NS
    return cls(action="COMMEMORATE", target_id="lore.a", arguments={})


def turn(p, *, sdk=False, ok=False, failure="RETRYABLE_TRANSPORT",
         code="RETRYABLE_TRANSPORT", settled=None, observation=None, http_status=None):
    failure = FailureClass(failure) if sdk and failure else failure
    fields = dict(ok=ok, observation=observation,
                  error={"code": code} if code else None, settled=settled,
                  http_status=http_status, failure=failure,
                  idempotency_key="fixture.key", request_id="fixture.request", raw={})
    command = CommandResult(**fields) if sdk else NS(**fields)
    fields = dict(ok=ok, failure=failure, proposal=p, result=command, reason=None)
    return TurnResult(**fields) if sdk else NS(**fields)


BEFORE = {"sequence": 1, "self": "player.a", "world_id": "world.a",
          "location": {"room_id": "room.a"}}
AFTER = {**BEFORE, "sequence": 2}


class AmbiguousOutcomeTests(unittest.TestCase):
    def setup_case(self, mind=None, sdk=False):
        journal = OutcomeJournal(mind)
        journal.begin_session()
        p = proposal(sdk)
        journal.note(BEFORE, p)
        memory, progress = RecordingMemory(), []
        agenda = NS(mark_progress=lambda **kw: progress.append(kw))
        return journal, p, memory, progress, agenda

    def assert_unresolved(self, journal, p, memory, progress, counts):
        self.assertEqual(counts["unknown"], 1, "no reply is not a definitive rejection")
        self.assertEqual((counts["accepted"], counts["rejected"]), (0, 0))
        self.assertEqual(journal.rows[0]["status"], "unknown")
        self.assertEqual(journal.processed, [], "unknown receipts cannot consume deduplication IDs")
        self.assertNotIn("outcome", journal.rows[0])
        self.assertEqual((journal.counters["accepted"], journal.counters["rejected"]), (0, 0))
        self.assertEqual(memory.facts, [])
        self.assertEqual(progress, [])
        self.assertTrue(journal.is_pending(BEFORE, p), "unresolved one-shot must remain suppressed")

    def test_namespace_no_answer_stays_unknown_and_unprocessed(self):
        j, p, m, progress, agenda = self.setup_case()
        for _ in range(2):
            counts = j.reconcile([turn(p)], m, agenda)
            self.assert_unresolved(j, p, m, progress, counts)

    @unittest.skipIf(ActionProposal is None, "optional noema-client not installed")
    def test_sdk_no_answer_stays_unknown_and_unprocessed(self):
        j, p, m, progress, agenda = self.setup_case(sdk=True)
        counts = j.reconcile([turn(p, sdk=True)], m, agenda)
        self.assert_unresolved(j, p, m, progress, counts)

    def test_unknown_one_shot_survives_session_rollover_and_reload(self):
        for reload_first in (False, True):
            with self.subTest(reload_first=reload_first), tempfile.TemporaryDirectory() as directory:
                mind = Path(directory)
                j, p, m, _, _ = self.setup_case(mind)
                j.reconcile([turn(p)], m)
                if reload_first:
                    j = OutcomeJournal(mind)
                j.begin_session()
                j = OutcomeJournal(mind)
                self.assertTrue(j.is_pending(BEFORE, p), "lost response cannot release retry after restart")
                self.assertEqual(j.telemetry["retained_unknown"], 1)
                self.assertEqual(j.abandoned[0]["status"], "abandoned_unknown")
                self.assertEqual(j.processed, [])
                self.assertEqual(j.counters["rejected"], 0)

    def test_later_definitive_reply_reconciles_same_ordered_report_once(self):
        # The second note supplies canonical AFTER even while the first reply is
        # missing. It must never turn a lost response into acceptance by itself.
        j, p, m, progress, agenda = self.setup_case()
        later = NS(action="WAIT", target_id=None, arguments={})
        j.note(AFTER, later)
        j.reconcile([turn(p)], m, agenda)
        accepted = turn(p, ok=True, failure=None, code=None, settled=True, observation=AFTER)
        report = NS(turns=[accepted])
        counts = j.reconcile(report, m, agenda)
        self.assertEqual(counts["accepted"], 1, "a prior unknown must not poison a later accepted reply")
        self.assertEqual(j.rows[0]["status"], "accepted")
        self.assertEqual(j.processed, [j.rows[0]["id"]])
        self.assertEqual(len(m.facts), 1)
        self.assertEqual(len(progress), 1)
        self.assertTrue(progress[0]["outcome"]["ok"])
        self.assertEqual(progress[0]["before"]["sequence"], 1)
        self.assertEqual(progress[0]["canonical"]["sequence"], 2)
        again = j.reconcile(report, m, agenda)
        self.assertEqual((again["accepted"], again["duplicate"]), (0, 1))
        self.assertEqual((len(m.facts), len(progress)), (1, 1))

    def test_explicit_definitive_rejection_remains_reeligible(self):
        for sdk in (False, True) if ActionProposal is not None else (False,):
            with self.subTest(sdk=sdk):
                j, p, m, progress, agenda = self.setup_case(sdk=sdk)
                rejected = turn(p, sdk=sdk, failure="ACTION_REJECTED", code="DENIED",
                                settled=True, observation=AFTER, http_status=200)
                counts = j.reconcile([rejected], m, agenda)
                self.assertEqual(counts["rejected"], 1)
                self.assertEqual(j.rows[0]["status"], "rejected")
                self.assertFalse(j.is_pending(BEFORE, p))
                self.assertEqual(m.facts, [])

    def test_http_5xx_and_store_failure_without_settlement_proof_are_unknown(self):
        # SDK classify() labels these ACTION_REJECTED / SETTLEMENT_FAILURE.
        # Those classes alone are not authoritative proof of non-execution.
        for sdk in (False, True) if ActionProposal is not None else (False,):
            for failure, code in (("ACTION_REJECTED", "INTERNAL_ERROR"),
                                  ("SETTLEMENT_FAILURE", "CONFLICT")):
                with self.subTest(sdk=sdk, failure=failure):
                    j, p, m, progress, agenda = self.setup_case(sdk=sdk)
                    result = turn(p, sdk=sdk, failure=failure, code=code, http_status=503)
                    counts = j.reconcile([result], m, agenda)
                    self.assert_unresolved(j, p, m, progress, counts)

    def test_command_only_transport_failure_overrides_generic_turn_rejection(self):
        for sdk in (False, True) if ActionProposal is not None else (False,):
            with self.subTest(sdk=sdk):
                j, p, m, progress, agenda = self.setup_case(sdk=sdk)
                result = turn(p, sdk=sdk, failure="RETRYABLE_TRANSPORT", code=None)
                # Only CommandResult retains the transport failure. The wrapper
                # can be generic ACTION_REJECTED or omit its failure entirely.
                for wrapper_failure in (None, "ACTION_REJECTED"):
                    result.failure = (FailureClass(wrapper_failure)
                                      if sdk and wrapper_failure else wrapper_failure)
                    counts = j.reconcile([result], m, agenda)
                    self.assert_unresolved(j, p, m, progress, counts)

    def test_bare_false_without_any_rejection_proof_stays_unknown(self):
        for sdk in (False, True) if ActionProposal is not None else (False,):
            with self.subTest(sdk=sdk):
                j, p, m, progress, agenda = self.setup_case(sdk=sdk)
                result = turn(p, sdk=sdk, failure=None, code=None)
                counts = j.reconcile([result], m, agenda)
                self.assert_unresolved(j, p, m, progress, counts)

    def test_code_only_and_masked_store_ambiguity_without_http_status(self):
        codes = ("RETRYABLE_TRANSPORT", "SETTLEMENT_RETRY", "SETTLEMENT_RESYNC",
                 "HTTP_503", "57014", "canceling statement due to statement timeout")
        for sdk in (False, True) if ActionProposal is not None else (False,):
            for code in codes:
                for masked in (False, True):
                    with self.subTest(sdk=sdk, code=code, masked=masked):
                        j, p, m, progress, agenda = self.setup_case(sdk=sdk)
                        result = turn(p, sdk=sdk, ok=masked,
                                      failure=None if masked else "ACTION_REJECTED",
                                      code=code, observation=AFTER if masked else None)
                        if masked:
                            # Mirrors the WS observation-present ok=True wrapper.
                            # Raw rejection and canonical AFTER do not make a
                            # transient store failure a definitive action verdict.
                            result.result.raw = {"body": {"ok": False, "error": {"code": code}}}
                        counts = j.reconcile([result], m, agenda)
                        self.assert_unresolved(j, p, m, progress, counts)

    def test_local_invalid_proposal_and_explicit_raw_rejection_release_pending(self):
        for sdk in (False, True) if ActionProposal is not None else (False,):
            for kind in ("local", "raw", "masked_raw"):
                with self.subTest(sdk=sdk, kind=kind):
                    j, p, m, progress, agenda = self.setup_case(sdk=sdk)
                    result = turn(p, sdk=sdk, ok=kind == "masked_raw",
                                  failure="INVALID_PROPOSAL" if kind == "local" else None,
                                  code="INVALID_ACTION" if kind == "local" else None)
                    if kind != "local":
                        result.result.raw = {"body": {"ok": False, "error": {"code": "DENIED"}}}
                    counts = j.reconcile([result], m, agenda)
                    self.assertEqual((counts["accepted"], counts["rejected"], counts["unknown"]), (0, 1, 0))
                    self.assertEqual(j.rows[0]["status"], "rejected")
                    self.assertEqual(j.processed, [j.rows[0]["id"]])
                    self.assertFalse(j.is_pending(BEFORE, p))
                    self.assertEqual(m.facts, [])
                    self.assertEqual(progress, [])
                    again = j.reconcile([result], m, agenda)
                    self.assertEqual((again["rejected"], again["duplicate"]), (0, 1))


if __name__ == "__main__":
    unittest.main()
